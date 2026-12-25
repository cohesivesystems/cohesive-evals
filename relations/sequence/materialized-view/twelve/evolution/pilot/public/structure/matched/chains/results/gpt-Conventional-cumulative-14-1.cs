using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly SearchStore store;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        store = new SearchStore(sql, db, name, size, routesOnly: false);
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync();
    public Task<Document?> GetAsync(string id) => store.GetAsync<Document>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => store.ApplyAsync(before, after);
}

public sealed class RouteSearch
{
    readonly SearchStore store;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        store = new SearchStore(sql, db, name, size, routesOnly: true);
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => store.GetAsync<RouteDocument>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => store.ApplyAsync(before, after);
}

internal sealed class SearchStore
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;
    readonly bool routesOnly;

    internal SearchStore(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, bool routesOnly)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.db = db;
        this.routesOnly = routesOnly;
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
        await using var transaction = await sql.BeginTransactionAsync();
        // Both outputs can initialize the same tables on separate sessions.
        await using var schemaLock = Command("select pg_advisory_xact_lock($1)", 0x536561726368L);
        await schemaLock.ExecuteNonQueryAsync();
        await using var command = Command("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
            primary key(scope,root));
        """);
        await command.ExecuteNonQueryAsync();
        await transaction.CommitAsync();
    }

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw new InvalidOperationException("No published view.");
        return body is string json ? JsonSerializer.Deserialize<T>(json) : null;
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
            await using var checkpoint = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await checkpoint.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var retire = Command("delete from builds where name=$1 and last_root is null", name);
        await retire.ExecuteNonQueryAsync();
        await using var complete = Command("update builds set last_root=null where id=$1", scope);
        await complete.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var image = after ?? before;
        if (routesOnly && image is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (image)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or EquipmentAssignment:
                var ids = new object?[] { before, after }.OfType<object>()
                    .Select(Owner).OfType<string>().Distinct(StringComparer.Ordinal);
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = new object?[] { before, after }.OfType<DispatchNote>()
                    .Select(note => note.ShipmentId).Distinct(StringComparer.Ordinal).ToArray();
                await RefreshOwners(scope, shipmentIds, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 and not s.cancelled
                    order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                var pairs = new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(alias => (alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
                var activePairs = await ReadBounded("""
                    select pair.customer_id,pair.facility_id
                    from jsonb_to_recordset($1::jsonb) as pair(customer_id text, facility_id text)
                    join customers c on c.id=pair.customer_id
                    where exists (
                        select 1 from stops s join loads l on l.id=s.load_id
                        where s.facility_id=pair.facility_id and l.customer_id=c.id and not s.cancelled
                    )
                    limit 101
                    """, SerializePairs(pairs), r => (CustomerId: r.GetString(0), FacilityId: r.GetString(1)));
                var matchingFacilities = await Names("facilities", activePairs.Select(pair => pair.FacilityId));
                var matchingPairs = activePairs.Where(pair => matchingFacilities.ContainsKey(pair.FacilityId)).ToArray();
                if (matchingPairs.Length > 0)
                    await RefreshOwners(scope, SerializePairs(matchingPairs), """
                        select distinct l.id
                        from jsonb_to_recordset($1::jsonb) as pair(customer_id text, facility_id text)
                        join customers c on c.id=pair.customer_id
                        join stops s on s.facility_id=pair.facility_id
                        join loads l on l.id=s.load_id and l.customer_id=c.id
                        where l.id>$2 and not s.cancelled order by l.id limit $3
                        """);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2
                    union
                    select l.id from equipment e
                    join equipment_assignments a on a.equipment_id=e.id
                    join loads l on l.id=a.load_id
                    where e.type_id=$1 and l.id>$2
                    order by id limit $3
                    """);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from loads where equipment_id=$1 and id>$2
                    union
                    select l.id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id=$1 and l.id>$2
                    order by id limit $3
                    """);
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

    static string? Owner(object row) => row switch
    {
        Stop s => s.Cancelled ? null : s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshOwners(Guid scope, object key, string query)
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

    static string SerializePairs(IEnumerable<(string CustomerId, string FacilityId)> pairs) =>
        JsonSerializer.Serialize(pairs.Select(pair => new
        {
            customer_id = pair.CustomerId,
            facility_id = pair.FacilityId
        }));

    Task<List<T>> Children<T>(string query, string[] owners, Func<NpgsqlDataReader, T> read) =>
        owners.Length == 0 ? Task.FromResult(new List<T>()) : ReadBounded(query, owners, read);

    async Task<List<T>> ReadBounded<T>(string query, object keys, Func<NpgsqlDataReader, T> read)
    {
        List<T> items = [];
        await using var command = Command(query, keys);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection)
            .Find(Builders<Item>.Filter.In(i => i.Id, ids)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    async Task<ILookup<string, Visit>> ReadVisits(List<Load> loads, string[] owners,
        Dictionary<string, Customer> customers)
    {
        var stops = await Children("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));

        var customersByLoad = loads.Where(load => load.CustomerId is string id && customers.ContainsKey(id))
            .ToDictionary(load => load.Id, load => load.CustomerId!, StringComparer.Ordinal);
        var aliasPairs = stops
            .Where(stop => customersByLoad.ContainsKey(stop.LoadId) && facilities.ContainsKey(stop.FacilityId))
            .Select(stop => (customersByLoad[stop.LoadId], stop.FacilityId)).Distinct().ToArray();
        Dictionary<(string CustomerId, string FacilityId), string> aliases = [];
        if (aliasPairs.Length > 0)
        {
            var rows = await ReadBounded("""
                select a.customer_id,a.facility_id,a.name
                from jsonb_to_recordset($1::jsonb) as pair(customer_id text, facility_id text)
                join facility_aliases a on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id
                limit 101
                """, SerializePairs(aliasPairs), r => (Pair: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)));
            aliases = rows.ToDictionary(row => row.Pair, row => row.Name);
        }

        string? FacilityName(Stop stop)
        {
            if (!facilities.TryGetValue(stop.FacilityId, out var facilityName))
                return null;
            if (customersByLoad.TryGetValue(stop.LoadId, out var customerId) &&
                aliases.TryGetValue((customerId, stop.FacilityId), out var aliasName))
                return aliasName;
            return facilityName;
        }

        return stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacilityName(s)));
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        var loadQuery = routesOnly
            ? "select id,reference,customer_id from loads where id=any($1)"
            : "select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)";
        await using (var command = Command(loadQuery, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1),
                    routesOnly ? null : rows[2] as string, rows[routesOnly ? 2 : 3] as string,
                    routesOnly ? null : rows[4] as string));

        async Task<Dictionary<string, T>> ReadLookup<T>(string query, IEnumerable<string?> keys,
            Func<NpgsqlDataReader, T> read, Func<T, string> id)
        {
            var rows = await Children(query, keys.OfType<string>().Distinct().ToArray(), read);
            return rows.ToDictionary(id, StringComparer.Ordinal);
        }
        var customerQuery = routesOnly
            ? "select id,name from customers where id=any($1) limit 101"
            : "select id,name,external_reference,manager_id from customers where id=any($1) limit 101";
        var customers = await ReadLookup(customerQuery,
            loads.Select(l => l.CustomerId),
            r => new Customer(r.GetString(0), r.GetString(1), routesOnly ? null : r[2] as string,
                routesOnly ? null : r[3] as string), c => c.Id);
        var owners = loads.Select(l => l.Id).ToArray();
        var visits = await ReadVisits(loads, owners, customers);
        if (routesOnly)
        {
            await WriteDocuments(scope, ids, loads.Select(load => new RouteDocument(
                load.Id, load.Reference,
                load.CustomerId is string customerId ? customers.GetValueOrDefault(customerId)?.Name : null,
                visits[load.Id].ToArray())));
            return;
        }

        var carriers = await ReadLookup("select id,name from carriers where id=any($1) limit 101",
            loads.Select(l => l.CarrierId), r => new Carrier(r.GetString(0), r.GetString(1)), c => c.Id);
        var managers = await ReadLookup("select id,name from account_managers where id=any($1) limit 101",
            customers.Values.Select(c => c.ManagerId),
            r => new AccountManager(r.GetString(0), r.GetString(1)), m => m.Id);
        var assignments = await Children("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var equipment = await ReadLookup("select id,type_id from equipment where id=any($1) limit 101",
            loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId)),
            r => new Equipment(r.GetString(0), r.GetString(1)), e => e.Id);
        var equipmentTypes = await ReadLookup("select id,name from equipment_types where id=any($1) limit 101",
            equipment.Values.Select(e => e.TypeId), r => new EquipmentType(r.GetString(0), r.GetString(1)), t => t.Id);

        Task<List<(string Owner, Item Value)>> ReadItems(string table, string ownerColumn, string[] ownerIds) =>
            Children($"""
                select {ownerColumn},id,name from {table} where {ownerColumn}=any($1)
                order by id collate "C" limit 101
                """,
                ownerIds, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2))));
        var shipmentRows = await ReadItems("shipments", "load_id", owners);
        var shipments = shipmentRows.ToLookup(row => row.Owner, row => row.Value);
        var shipmentOwners = shipmentRows.ToDictionary(row => row.Value.Id, row => row.Owner, StringComparer.Ordinal);
        var events = (await ReadItems("tracking_events", "load_id", owners))
            .ToLookup(row => row.Owner, row => row.Value);
        var notes = (await ReadItems("dispatch_notes", "shipment_id", shipmentOwners.Keys.ToArray()))
            .ToLookup(row => shipmentOwners[row.Owner], row => row.Value);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        string? TypeName(string? equipmentId) =>
            equipmentId is not null && equipment.TryGetValue(equipmentId, out var asset)
                ? equipmentTypes.GetValueOrDefault(asset.TypeId)?.Name
                : null;

        var additionalEquipment = assignments.ToLookup(a => a.LoadId,
            a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)));
        var documents = loads.Select(l =>
        {
            var carrier = l.CarrierId is null ? null : carriers.GetValueOrDefault(l.CarrierId);
            var customer = l.CustomerId is null ? null : customers.GetValueOrDefault(l.CustomerId);
            var manager = customer?.ManagerId is string managerId ? managers.GetValueOrDefault(managerId) : null;
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                customer is null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier is null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                customer?.ExternalReference, manager?.Name, additionalEquipment[l.Id].ToArray());
        });
        await WriteDocuments(scope, ids, documents);
    }

    async Task WriteDocuments<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
    }
}
