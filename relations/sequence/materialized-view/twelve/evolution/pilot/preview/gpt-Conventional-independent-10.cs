using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<Document>(sql, db, name, size, operators), ISearch;

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize,
    NpgsqlDataSource operators)
    : Inputs(connection, database, pageSize) where TResult : class
{
    public async Task InitializeAsync()
    {
        await using var storage = await operators.OpenConnectionAsync();
        await using var command = new NpgsqlCommand("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text, body jsonb not null,
                primary key(scope,root));
            """, storage);
        await command.ExecuteNonQueryAsync();
    }

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return await command.ExecuteScalarAsync() switch
        {
            string json => JsonSerializer.Deserialize<TResult>(json),
            DBNull => null,
            _ => throw new InvalidOperationException("No published view.")
        };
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
            case Shipment or TrackingEvent
                or Stop
                or DispatchNote
                :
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

    readonly record struct FacilityPair(string CustomerId, string FacilityId);

    // The same paired key representation serves both alias reads and reverse paging.
    const string Pairs = """
        jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
        """;

    async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(a => new FacilityPair(a.CustomerId, a.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
        var existingPairs = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
        if (existingPairs.Length == 0)
            return;

        await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), $"""
            select distinct l.id from {Pairs}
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

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadRows("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, ids, r => new Load(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string, r[4] as string),
            bounded: false);
        var owners = loads.Select(l => l.Id).ToArray();
        var carriers = await SqlNames("carriers", loads.Select(l => l.CarrierId));
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var equipment = (await Read("""
            select id,type_id from equipment where id=any($1)
            """, DistinctKeys(loads.Select(l => l.EquipmentId)),
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = await SqlNames("equipment_types", equipment.Values.Select(e => e.TypeId));
        var managers = await SqlNames("account_managers", customers.Values.Select(c => c.ManagerId));
        var visits = await ReadVisits(loads, customers);
        var shipments = await Items("shipments", owners);
        var events = await Items("tracking_events", owners);
        var notes = await Items("dispatch_notes", owners);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        var documents = loads.Select(l =>
        {
            var customer = Lookup(customers, l.CustomerId);
            var unit = Lookup(equipment, l.EquipmentId);
            return new Document(l.Id, l.Reference, Lookup(carriers, l.CarrierId), customer?.Name,
                Lookup(types, unit?.TypeId), Lookup(preferences, customer?.Id), Lookup(profiles, l.CarrierId),
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                customer?.ExternalReference, Lookup(managers, customer?.ManagerId));
        });
        await Save(scope, ids, documents);
    }

    static T? Lookup<T>(Dictionary<string, T> values, string? key) where T : class =>
        key is null ? null : values.GetValueOrDefault(key);

    async Task<Dictionary<string, string>> SqlNames(string table, IEnumerable<string?> keys) =>
        (await Read($"select id,name from {table} where id=any($1)", DistinctKeys(keys),
            r => new Item(r.GetString(0), r.GetString(1)))).ToDictionary(i => i.Id, i => i.Name);

    async Task<ILookup<string, Item>> Items(string table, string[] owners) =>
        (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id",
            owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(x => x.Owner, x => x.Value);

    async Task<ILookup<string, Visit>> ReadVisits(Load[] loads, Dictionary<string, Customer> customers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id
            """, loads.Select(l => l.Id).ToArray(),
            r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var customerIds = loads.ToDictionary(l => l.Id, l => Lookup(customers, l.CustomerId)?.Id);
        var pairs = stops
            .Where(s => customerIds[s.LoadId] is not null && facilities.ContainsKey(s.FacilityId))
            .Select(s => new FacilityPair(customerIds[s.LoadId]!, s.FacilityId))
            .Distinct().ToArray();
        var aliases = await ReadAliases(pairs);

        return stops.ToLookup(s => s.LoadId, s =>
        {
            var facilityName = facilities.GetValueOrDefault(s.FacilityId);
            var customerId = customerIds[s.LoadId];
            var displayName = customerId is not null &&
                aliases.TryGetValue(new FacilityPair(customerId, s.FacilityId), out var alias)
                ? alias : facilityName;
            return new Visit(s.Id, s.Sequence, displayName);
        });
    }

    async Task<Dictionary<FacilityPair, string>> ReadAliases(FacilityPair[] pairs)
    {
        if (pairs.Length == 0)
            return [];
        var aliases = await ReadRows($"""
            select a.customer_id,a.facility_id,a.name from {Pairs}
            join facility_aliases a on a.customer_id=pair."CustomerId" and a.facility_id=pair."FacilityId"
            """, JsonSerializer.Serialize(pairs),
            r => (Pair: new FacilityPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)));
        return aliases.ToDictionary(a => a.Pair, a => a.Name);
    }

    async Task Save(Guid scope, string[] ids, IEnumerable<Document> documents)
    {
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await Execute("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
    }
}

public abstract class Inputs(NpgsqlConnection connection, IMongoDatabase database, int pageSize)
{
    protected readonly NpgsqlConnection sql = connection;
    protected readonly IMongoDatabase db = database;
    protected readonly int size = pageSize;

    protected NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    protected async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
    }

    protected async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    protected static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    protected Task<T[]> Read<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map) =>
        keys.Length == 0 ? Task.FromResult(Array.Empty<T>()) : ReadRows(query, keys, map);

    protected async Task<T[]> ReadRows<T>(string query, object key, Func<NpgsqlDataReader, T> map,
        bool bounded = true)
    {
        await using var command = Command(bounded ? query + " limit 101" : query, key);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (bounded && result.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0) return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }
}
