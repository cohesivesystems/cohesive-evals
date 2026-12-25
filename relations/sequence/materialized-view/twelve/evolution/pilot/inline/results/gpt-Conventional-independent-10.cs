using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
        // The supplied open session handles both transactional writes and reads.
        _ = operators;
    }
}


public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize)
    : Inputs(connection, database, pageSize) where TResult : class
{
    readonly record struct AliasPair(string CustomerId, string FacilityId);

    public async Task InitializeAsync()
    {
        await using var command = Command("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text, body jsonb not null,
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

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return row.IsDBNull(0) ? null : JsonSerializer.Deserialize<TResult>(row.GetString(0));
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
            await using var checkpoint = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await checkpoint.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var remove = Command("delete from builds where name=$1 and last_root is null", name);
        await remove.ExecuteNonQueryAsync();
        await using var complete = Command("update builds set last_root=null where id=$1", scope);
        await complete.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (after ?? before)
        {
            case FacilityAlias:
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
                break;
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent or Stop or DispatchNote:
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner)
                    .Distinct(StringComparer.Ordinal);
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id collate "C">$2 and l.id>$2
                    order by l.id limit $3
                    """);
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
            .Select(alias => new AliasPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var existingPairs = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (existingPairs.Length == 0)
            return;

        // Page the union of the old and new owners so a load can only occur once.
        await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            where l.id>$2 and exists (
                select 1 from stops s where s.load_id=l.id and s.facility_id=pair."FacilityId"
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
        var loads = await LoadRows(ids);
        var owners = loads.Select(load => load.Id).ToArray();
        var carriers = await SqlNames("carriers", loads.Select(load => load.CarrierId));
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctKeys(loads.Select(load => load.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(customer => customer.Id);
        var managers = await SqlNames("account_managers", customers.Values.Select(customer => customer.ManagerId));
        var equipmentTypes = await SqlNames("equipment", loads.Select(load => load.EquipmentId), "type_id");
        var types = await SqlNames("equipment_types", equipmentTypes.Values);

        var visits = await ReadVisits(loads, owners, customers);
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = await Items("dispatch_notes");
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        await Save(scope, ids, loads.Select(load =>
        {
            var customer = Match(customers, load.CustomerId);
            var carrier = Match(carriers, load.CarrierId);
            return new Document(load.Id, load.Reference, carrier, customer?.Name,
                Match(types, Match(equipmentTypes, load.EquipmentId)),
                Match(preferences, customer?.Id),
                carrier is null ? null : Match(profiles, load.CarrierId),
                visits[load.Id].ToArray(), shipments[load.Id].ToArray(),
                events[load.Id].ToArray(), notes[load.Id].ToArray(),
                customer?.ExternalReference, Match(managers, customer?.ManagerId));
        }));
    }

    async Task<List<Load>> LoadRows(string[] ids)
    {
        await using var command = Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        var loads = new List<Load>(ids.Length);
        while (await rows.ReadAsync())
            loads.Add(new Load(rows.GetString(0), rows.GetString(1),
                rows[2] as string, rows[3] as string, rows[4] as string));
        return loads;
    }

    async Task<Dictionary<string, string>> SqlNames(string table, IEnumerable<string?> keys, string column = "name")
    {
        var rows = await Read($"select id,{column} from {table} where id=any($1)", DistinctKeys(keys),
            r => new Item(r.GetString(0), r.GetString(1)));
        return rows.ToDictionary(row => row.Id, row => row.Name);
    }

    static T? Match<T>(Dictionary<string, T> rows, string? key) where T : class =>
        key is null ? null : rows.GetValueOrDefault(key);

    async Task<ILookup<string, Visit>> ReadVisits(List<Load> loads, string[] owners,
        Dictionary<string, Customer> customers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(stop => stop.FacilityId));
        var customerByLoad = loads.ToDictionary(load => load.Id, load => Match(customers, load.CustomerId));

        var pairs = new HashSet<AliasPair>();
        foreach (var stop in stops)
        {
            if (customerByLoad[stop.LoadId] is { } customer && facilities.ContainsKey(stop.FacilityId))
                pairs.Add(new AliasPair(customer.Id, stop.FacilityId));
        }

        var requested = pairs.ToArray();
        // Multi-array unnest pairs the keys by position.
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name
            from unnest($1::text[],$2::text[]) as pair(customer_id,facility_id)
            join facility_aliases a on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id
            """, requested.Select(pair => pair.CustomerId).ToArray(),
            r => (Pair: new AliasPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)requested.Select(pair => pair.FacilityId).ToArray()))
            .ToDictionary(alias => alias.Pair, alias => alias.Name);

        return stops.ToLookup(stop => stop.LoadId, stop =>
        {
            var found = facilities.TryGetValue(stop.FacilityId, out var facilityName);
            if (found && customerByLoad[stop.LoadId] is { } customer &&
                aliases.TryGetValue(new AliasPair(customer.Id, stop.FacilityId), out var alias))
                facilityName = alias;
            return new Visit(stop.Id, stop.Sequence, facilityName);
        });
    }

    async Task Save(Guid scope, string[] ids, IEnumerable<Document> documents)
    {
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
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

    protected async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    protected async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map, params object[] extra)
    {
        if (keys.Count == 0) return [];
        await using var command = Command(query + " limit 101", [keys.ToArray(), .. extra]);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (result.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    protected static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

}
