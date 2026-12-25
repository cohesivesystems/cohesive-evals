using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly record struct FacilityPair(string CustomerId, string FacilityId);

    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.db = db;
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    public Task InitializeAsync() => Execute("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b
            left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return await command.ExecuteScalarAsync() switch
        {
            null => throw new InvalidOperationException("No published view."),
            string json => JsonSerializer.Deserialize<Document>(json),
            _ => null
        };
    }

    async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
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
            await Execute("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from builds where name=$1 and last_root is null", name);
        await Execute("update builds set last_root=null where id=$1", scope);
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
            case Shipment or TrackingEvent or Stop or DispatchNote:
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
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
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
            case AccountManager m:
                await RefreshOwners(scope, m.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Carrier c:
                await Direct("carrier_id", c.Id);
                break;
            case Customer c:
                await Direct("customer_id", c.Id);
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

    async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => new FacilityPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var existingPairs = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (existingPairs.Length == 0)
            return;

        await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            where l.id>$2 and exists (
                select 1 from stops s where s.facility_id=pair."FacilityId" and s.load_id=l.id
            )
            order by l.id limit $3
            """);
    }

    async Task RefreshOwners(Guid scope, string key, string query)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, key, cursor, size);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    Task<List<T>> ReadRelated<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read) =>
        keys.Length == 0 ? Task.FromResult(new List<T>()) : ReadBounded(query, (object)keys, read);

    async Task<List<T>> ReadBounded<T>(string query, object key, Func<NpgsqlDataReader, T> read)
    {
        List<T> items = [];
        await using var command = Command(query, key);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<FacilityPair, string>> ReadAliases(
        IEnumerable<Stop> stops, Dictionary<string, Customer> customersByLoad,
        Dictionary<string, string> facilities)
    {
        var pairs = stops
            .Where(stop => customersByLoad.ContainsKey(stop.LoadId) && facilities.ContainsKey(stop.FacilityId))
            .Select(stop => new FacilityPair(customersByLoad[stop.LoadId].Id, stop.FacilityId))
            .Distinct().ToArray();
        if (pairs.Length == 0)
            return [];

        var aliases = await ReadBounded("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
                on a.customer_id=pair."CustomerId" and a.facility_id=pair."FacilityId"
            limit 101
            """, JsonSerializer.Serialize(pairs),
            row => (Pair: new FacilityPair(row.GetString(0), row.GetString(1)), Name: row.GetString(2)));
        return aliases.ToDictionary(alias => alias.Pair, alias => alias.Name);
    }

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection)
            .Find(filter, new FindOptions { Collation = new Collation("simple") })
            .Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    static string? OptionalText(NpgsqlDataReader row, int column) =>
        row.IsDBNull(column) ? null : row.GetString(column);

    static T? Lookup<T>(Dictionary<string, T> rows, string? key) where T : class =>
        key is null ? null : rows.GetValueOrDefault(key);

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        await using (var command = Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                    OptionalText(rows, 3), OptionalText(rows, 4)));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await ReadRelated("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1)
            order by sequence,id collate "C" limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await ReadRelated($"""select load_id,id,name from {table} where load_id=any($1) order by id collate "C" limit 101""",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var notes = await ReadItems("dispatch_notes");
        var carriers = (await ReadRelated("select id,name from carriers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var customers = (await ReadRelated(
            "select id,name,external_reference,manager_id from customers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), OptionalText(r, 2), OptionalText(r, 3))))
            .ToDictionary(c => c.Id);
        var managers = (await ReadRelated("select id,name from account_managers where id=any($1) limit 101",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1))))
            .ToDictionary(m => m.Id);
        var equipment = (await ReadRelated("select id,type_id from equipment where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.EquipmentId)), r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id);
        var types = (await ReadRelated("select id,name from equipment_types where id=any($1) limit 101",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1))))
            .ToDictionary(t => t.Id);
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var customersByLoad = loads
            .Where(load => load.CustomerId is not null && customers.ContainsKey(load.CustomerId))
            .ToDictionary(load => load.Id, load => customers[load.CustomerId!]);
        var aliases = await ReadAliases(stops, customersByLoad, facilities);
        var visits = stops.ToLookup(stop => stop.LoadId, stop =>
        {
            var facilityName = facilities.GetValueOrDefault(stop.FacilityId);
            if (customersByLoad.TryGetValue(stop.LoadId, out var customer) &&
                aliases.TryGetValue(new FacilityPair(customer.Id, stop.FacilityId), out var alias))
                facilityName = alias;
            return new Visit(stop.Id, stop.Sequence, facilityName);
        });
        var documents = loads.Select(load =>
        {
            var carrier = Lookup(carriers, load.CarrierId);
            var customer = customersByLoad.GetValueOrDefault(load.Id);
            var type = Lookup(types, Lookup(equipment, load.EquipmentId)?.TypeId);
            return new Document(load.Id, load.Reference, carrier?.Name, customer?.Name, type?.Name,
                Lookup(preferences, customer?.Id), Lookup(profiles, carrier?.Id),
                visits[load.Id].ToArray(), shipments[load.Id].ToArray(), events[load.Id].ToArray(),
                notes[load.Id].ToArray(), customer?.ExternalReference,
                Lookup(managers, customer?.ManagerId)?.Name);
        });
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (loads.Count > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents));
    }
}
