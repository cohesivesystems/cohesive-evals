using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;
    readonly NpgsqlDataSource operators;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.db = db;
        this.operators = operators;
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    public async Task InitializeAsync()
    {
        await using var command = operators.CreateCommand("""
        create table if not exists public.builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text);
        create unique index if not exists build_state on public.builds(name,(last_root is null));
        create table if not exists public.documents(
            scope uuid references public.builds on delete cascade, root text collate "C", body jsonb not null,
            primary key(scope,root));
        """);
        await command.ExecuteNonQueryAsync();
    }

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        return body switch
        {
            string json => JsonSerializer.Deserialize<Document>(json),
            DBNull => null,
            _ => throw new InvalidOperationException("No published view.")
        };
    }

    async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    public async Task BackfillAsync()
    {
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
        await using var start = Command("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name);
        Guid scope;
        string cursor;
        await using (var row = await start.ExecuteReaderAsync())
        {
            await row.ReadAsync();
            scope = row.GetGuid(0);
            cursor = row.GetString(1);
        }
        while (true)
        {
            var ids = await Keys("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
                break;
            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids);
            cursor = ids[^1];
            await using var save = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await save.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var retire = Command("delete from builds where name=$1 and last_root is null", name);
        await retire.ExecuteNonQueryAsync();
        await using var activate = Command("update builds set last_root=null where id=$1", scope);
        await activate.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or DispatchNote:
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case FacilityAlias:
                await RefreshAliasOwners(scope, new object?[] { before, after }.OfType<FacilityAlias>());
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Equipment e:
                await Direct("equipment_id", e.Id);
                break;
            case Carrier c:
                await Direct("carrier_id", c.Id);
                break;
            case Customer c:
                await Direct("customer_id", c.Id);
                break;
            case AccountManager manager:
                await RefreshOwners(scope, manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Profile profile:
                await RefreshOwners(scope, profile.Id, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences prefs:
                await RefreshOwners(scope, prefs.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();

        Task Direct(string column, string id) => RefreshOwners(scope, id,
            $"select id from loads where {column}=$1 and id>$2 order by id limit $3");
    }

    static string Owner(object row) => row switch
    {
        Stop s => s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        DispatchNote n => n.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshAliasOwners(Guid scope, IEnumerable<FacilityAlias> images)
    {
        var pairs = images.Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
        var matched = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
        if (matched.Length == 0)
            return;

        await RefreshOwners(scope, matched.Select(p => p.CustomerId).ToArray(), """
            select distinct l.id
            from unnest($1::text[], $4::text[]) as pair(customer_id, facility_id)
            join customers c on c.id=pair.customer_id
            join loads l on l.customer_id=c.id
            join stops s on s.facility_id=pair.facility_id and s.load_id=l.id
            where l.id>$2 order by l.id limit $3
            """, (object)matched.Select(p => p.FacilityId).ToArray());
    }

    async Task RefreshOwners(Guid scope, object key, string query, params object[] additionalParameters)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, [key, cursor, size, .. additionalParameters]);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    Task<List<T>> ReadBounded<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read) =>
        keys.Length == 0 ? Task.FromResult(new List<T>()) : ReadBounded(query, read, (object)keys);

    async Task<List<T>> ReadBounded<T>(string query, Func<NpgsqlDataReader, T> read, params object[] args)
    {
        List<T> items = [];
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<string, T>> Lookup<T>(string query, IEnumerable<string?> keys,
        Func<NpgsqlDataReader, T> read) =>
        (await ReadBounded(query, DistinctKeys(keys), r => (Id: r.GetString(0), Value: read(r))))
        .ToDictionary(row => row.Id, row => row.Value, StringComparer.Ordinal);

    static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    static string? OptionalText(NpgsqlDataReader row, int column) =>
        row.IsDBNull(column) ? null : row.GetString(column);

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection)
            .Find(Builders<Item>.Filter.In(i => i.Id, ids)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name, StringComparer.Ordinal);
    }

    async Task<Dictionary<(string CustomerId, string FacilityId), string>> ReadAliases(
        IEnumerable<(string CustomerId, string FacilityId)> requestedPairs)
    {
        var pairs = requestedPairs.Distinct().ToArray();
        if (pairs.Length == 0)
            return [];

        var aliases = await ReadBounded("""
            select a.customer_id, a.facility_id, a.name
            from unnest($1::text[], $2::text[]) as pair(customer_id, facility_id)
            join facility_aliases a on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id
            limit 101
            """, r => (Pair: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            pairs.Select(p => p.CustomerId).ToArray(), pairs.Select(p => p.FacilityId).ToArray());
        return aliases.ToDictionary(a => a.Pair, a => a.Name);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        List<Load> loads = [];
        await using (var command = Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                    OptionalText(rows, 3), OptionalText(rows, 4)));

        var carriers = await Lookup("select id,name from carriers where id=any($1) limit 101",
            loads.Select(l => l.CarrierId), r => r.GetString(1));
        var customers = await Lookup("""
            select id,name,external_reference,manager_id from customers where id=any($1) limit 101
            """, loads.Select(l => l.CustomerId),
            r => new Customer(r.GetString(0), r.GetString(1), OptionalText(r, 2), OptionalText(r, 3)));
        var equipment = await Lookup("select id,type_id from equipment where id=any($1) limit 101",
            loads.Select(l => l.EquipmentId), r => r.GetString(1));
        var equipmentTypes = await Lookup("select id,name from equipment_types where id=any($1) limit 101",
            equipment.Values, r => r.GetString(1));
        var managers = await Lookup("select id,name from account_managers where id=any($1) limit 101",
            customers.Values.Select(c => c.ManagerId), r => r.GetString(1));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await ReadBounded("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1)
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await ReadBounded($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\" limit 101",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var notes = await ReadItems("dispatch_notes");
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var stopsByLoad = stops.ToLookup(s => s.LoadId);
        var aliases = await ReadAliases(
            from load in loads
            where load.CustomerId is not null && customers.ContainsKey(load.CustomerId)
            from stop in stopsByLoad[load.Id]
            where facilities.ContainsKey(stop.FacilityId)
            select (load.CustomerId, stop.FacilityId));

        string? FacilityName(Customer? customer, string facilityId)
        {
            if (!facilities.TryGetValue(facilityId, out var facilityName))
                return null;
            return customer is not null && aliases.TryGetValue((customer.Id, facilityId), out var alias)
                ? alias : facilityName;
        }

        var documents = loads.Select(l =>
        {
            var customer = Find(customers, l.CustomerId);
            var typeId = Find(equipment, l.EquipmentId);
            var visits = stopsByLoad[l.Id].Select(s =>
                new Visit(s.Id, s.Sequence, FacilityName(customer, s.FacilityId))).ToArray();
            return new Document(l.Id, l.Reference, Find(carriers, l.CarrierId), customer?.Name,
                Find(equipmentTypes, typeId), Find(preferences, l.CustomerId), Find(profiles, l.CarrierId),
                visits, shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                customer?.ExternalReference, Find(managers, customer?.ManagerId));
        });
        await using var remove = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await remove.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents (scope, root, body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
    }

    static T? Find<T>(Dictionary<string, T> values, string? key) where T : class =>
        key is null ? null : values.GetValueOrDefault(key);
}
