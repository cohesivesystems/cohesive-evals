using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;

    readonly record struct FacilityPair(string CustomerId, string FacilityId);

    const string RequestedPairs = """
        jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
        """;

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
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw new InvalidOperationException("No published view.");
        return body is string json ? JsonSerializer.Deserialize<Document>(json) : null;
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
            case Stop or Shipment or TrackingEvent or DispatchNote:
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 order by l.id limit $3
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

    async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => new FacilityPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var existingPairs = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (existingPairs.Length == 0)
            return;

        await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), $"""
            select distinct l.id from {RequestedPairs}
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            join stops s on s.load_id=l.id and s.facility_id=pair."FacilityId"
            where l.id>$2 order by l.id limit $3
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

    async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map)
    {
        if (keys.Count == 0)
            return [];
        return await ReadBounded(query, keys.ToArray(), map);
    }

    async Task<T[]> ReadBounded<T>(string query, object key, Func<NpgsqlDataReader, T> map)
    {
        await using var command = Command(query + " limit 101", key);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (result.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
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

    async Task<ILookup<string, Visit>> ReadVisits(string[] owners, Dictionary<string, string> customersByLoad)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var pairs = new HashSet<FacilityPair>();
        foreach (var stop in stops)
        {
            if (facilities.ContainsKey(stop.FacilityId) && customersByLoad.TryGetValue(stop.LoadId, out var customerId))
                pairs.Add(new FacilityPair(customerId, stop.FacilityId));
        }

        Dictionary<FacilityPair, string> aliases = [];
        if (pairs.Count > 0)
        {
            var rows = await ReadBounded($"""
                select a.customer_id,a.facility_id,a.name from {RequestedPairs}
                join facility_aliases a on a.customer_id=pair."CustomerId" and a.facility_id=pair."FacilityId"
                """, JsonSerializer.Serialize(pairs), r =>
                (Pair: new FacilityPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)));
            aliases = rows.ToDictionary(row => row.Pair, row => row.Name);
        }

        return stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacilityName(s)));

        string? FacilityName(Stop stop)
        {
            if (!facilities.TryGetValue(stop.FacilityId, out var facilityName))
                return null;
            if (customersByLoad.TryGetValue(stop.LoadId, out var customerId) &&
                aliases.TryGetValue(new FacilityPair(customerId, stop.FacilityId), out var alias))
                return alias;
            return facilityName;
        }
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var roots = new List<Load>();
        await using var command = Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                roots.Add(new Load(rows.GetString(0), rows.GetString(1),
                    rows[2] as string, rows[3] as string, rows[4] as string));
            }
        }
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string))).ToDictionary(c => c.Id);
        var equipment = (await Read("select id,type_id from equipment where id=any($1)",
            DistinctKeys(roots.Select(l => l.EquipmentId)),
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var equipmentTypes = (await Read("select id,name from equipment_types where id=any($1)",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id);
        var loads = roots.Select(root => (
            Root: root,
            Carrier: Match(carriers, root.CarrierId),
            Customer: Match(customers, root.CustomerId),
            Equipment: Match(equipment, root.EquipmentId))).ToArray();
        var owners = roots.Select(l => l.Id).ToArray();
        var managerNames = (await Read("""
            select id,name from account_managers where id=any($1)
            """, DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id);
        var customersByLoad = loads.Where(l => l.Customer != null)
            .ToDictionary(l => l.Root.Id, l => l.Customer!.Id);
        var visits = await ReadVisits(owners, customersByLoad);
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = await Items("dispatch_notes");
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var documents = loads.Select(l => new Document(l.Root.Id, l.Root.Reference, l.Carrier?.Name, l.Customer?.Name,
            Match(equipmentTypes, l.Equipment?.TypeId)?.Name,
            Match(preferences, l.Customer?.Id), Match(profiles, l.Carrier?.Id),
            visits[l.Root.Id].ToArray(), shipments[l.Root.Id].ToArray(), events[l.Root.Id].ToArray(),
            notes[l.Root.Id].ToArray(), l.Customer?.ExternalReference, Match(managerNames, l.Customer?.ManagerId)?.Name));
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (loads.Length > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents));
    }

    static T? Match<T>(Dictionary<string, T> rows, string? id) where T : class =>
        id == null ? null : rows.GetValueOrDefault(id);
}
