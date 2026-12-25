using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly SearchIndex index;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        index = new SearchIndex(sql, db, name, size, route: false);
    }

    public Task InitializeAsync() => index.InitializeAsync();
    public Task BackfillAsync() => index.BackfillAsync();
    public Task<Document?> GetAsync(string id) => index.GetAsync<Document>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => index.ApplyAsync(before, after);
}

public sealed class RouteSearch
{
    readonly SearchIndex index;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        index = new SearchIndex(sql, db, name, size, route: true);
    }

    public Task InitializeAsync() => index.InitializeAsync();
    public Task BackfillAsync() => index.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => index.GetAsync<RouteDocument>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => index.ApplyAsync(before, after);
}

sealed class SearchIndex
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;
    readonly bool route;

    readonly record struct FacilityPair(string CustomerId, string FacilityId);

    public SearchIndex(NpgsqlConnection sql, IMongoDatabase db, string name, int size, bool route)
    {
        this.route = route;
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

    public async Task InitializeAsync()
    {
        await using var command = Command("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text,
            route boolean not null default false);
        create unique index if not exists build_state on builds(name,route,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);
        await command.ExecuteNonQueryAsync();
    }

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null and route=$2", name, route);
        return await command.ExecuteScalarAsync() is Guid id
            ? id
            : throw new InvalidOperationException("No published view.");
    }

    public async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null and b.route=$3
            """, name, id, route);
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
            insert into builds(name,last_root,route) values($1,'',$2)
            on conflict(name,route,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name, route);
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
        await using var retire = Command("delete from builds where name=$1 and last_root is null and route=$2",
            name, route);
        await retire.ExecuteNonQueryAsync();
        await using var activate = Command("update builds set last_root=null where id=$1", scope);
        await activate.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (route && (after ?? before) is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or EquipmentAssignment:
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).OfType<string>().Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = new[] { before as DispatchNote, after as DispatchNote }
                    .OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray();
                await RefreshOwners(scope, shipmentIds, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 and not s.cancelled
                    order by s.load_id limit $3
                    """);
                break;
            case FacilityAlias:
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2
                    union
                    select l.id from equipment e join equipment_assignments a on a.equipment_id=e.id
                    join loads l on l.id=a.load_id
                    where e.type_id=$1 and a.load_id>$2
                    order by id limit $3
                    """);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from loads where equipment_id=$1 and id>$2
                    union
                    select l.id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id=$1 and a.load_id>$2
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
        Stop { Cancelled: true } => null,
        Stop s => s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(a => new FacilityPair(a.CustomerId, a.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
        var existingPairs = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
        if (existingPairs.Length == 0)
            return;

        await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            where l.id>$2 and exists (
                select 1 from stops s where s.facility_id=pair."FacilityId" and s.load_id=l.id
                    and not s.cancelled
            )
            order by l.id limit $3
            """);
    }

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

    async Task<Dictionary<FacilityPair, string>> AliasNames(FacilityPair[] pairs)
    {
        if (pairs.Length == 0)
            return [];

        var rows = await ReadBounded("""
            select customer_id,facility_id,name from facility_aliases
            where (customer_id,facility_id) in (select * from unnest($1::text[],$2::text[]))
            limit 101
            """, r => (Pair: new FacilityPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            pairs.Select(p => p.CustomerId).ToArray(), pairs.Select(p => p.FacilityId).ToArray());
        return rows.ToDictionary(r => r.Pair, r => r.Name);
    }

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        if (route)
        {
            await ReplaceRoutes(scope, ids);
            return;
        }

        var loads = new List<Load>();
        await using (var command = Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1),
                    rows[2] as string, rows[3] as string, rows[4] as string));

        static string[] LookupIds(IEnumerable<string?> keys) => keys.OfType<string>().Distinct().ToArray();
        var carriers = (await ReadBounded("select id,name from carriers where id=any($1) limit 101",
            LookupIds(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var customers = (await ReadBounded("""
            select id,name,external_reference,manager_id from customers where id=any($1) limit 101
            """,
            LookupIds(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var managers = (await ReadBounded("select id,name from account_managers where id=any($1) limit 101",
            LookupIds(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id);
        var owners = loads.Select(l => l.Id).ToArray();
        var assignments = await ReadBounded("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var assignmentsByLoad = assignments.ToLookup(a => a.LoadId);
        var equipment = (await ReadBounded("select id,type_id from equipment where id=any($1) limit 101",
            LookupIds(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id);
        var types = (await ReadBounded("select id,name from equipment_types where id=any($1) limit 101",
            LookupIds(equipment.Values.Select(e => e.TypeId)), r => new EquipmentType(r.GetString(0), r.GetString(1))))
            .ToDictionary(t => t.Id);

        var stops = await ReadStops(owners);
        var shipments = await ReadBounded("""
            select id,load_id,name from shipments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipmentsByLoad = shipments.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var events = (await ReadBounded("""
            select load_id,id,name from tracking_events where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => (LoadId: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(e => e.LoadId, e => e.Value);
        var shipmentOwners = shipments.ToDictionary(s => s.Id, s => s.LoadId);
        var notes = (await ReadBounded("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1)
            order by id collate "C" limit 101
            """, shipmentOwners.Keys.ToArray(),
            r => (LoadId: shipmentOwners[r.GetString(0)], Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(n => n.LoadId, n => n.Value);
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var visits = await ReadVisits(loads, customers, stops, facilities);

        string? TypeName(string? equipmentId) =>
            equipmentId is not null && equipment.TryGetValue(equipmentId, out var unit)
                ? types.GetValueOrDefault(unit.TypeId)?.Name
                : null;

        var documents = loads.Select(l =>
        {
            var customer = l.CustomerId is null ? null : customers.GetValueOrDefault(l.CustomerId);
            var manager = customer?.ManagerId is string managerId ? managers.GetValueOrDefault(managerId) : null;
            var carrier = l.CarrierId is null ? null : carriers.GetValueOrDefault(l.CarrierId);
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                customer is null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier is null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[l.Id],
                shipmentsByLoad[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                customer?.ExternalReference, manager?.Name,
                assignmentsByLoad[l.Id].Select(a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)))
                    .ToArray());
        });
        await WriteDocuments(scope, ids, documents);
    }

    async Task ReplaceRoutes(Guid scope, string[] ids)
    {
        List<Load> loads = [];
        await using (var command = Command("""
            select id,reference,customer_id from loads where id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), null, rows[2] as string, null));

        var customerIds = loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray();
        var customers = (await ReadBounded("select id,name from customers where id=any($1) limit 101",
            customerIds, r => new Customer(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var stops = await ReadStops(loads.Select(l => l.Id).ToArray());
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var visits = await ReadVisits(loads, customers, stops, facilities);
        var documents = loads.Select(l => new RouteDocument(l.Id, l.Reference,
            l.CustomerId is string customerId ? customers.GetValueOrDefault(customerId)?.Name : null,
            visits[l.Id]));
        await WriteDocuments(scope, ids, documents);
    }

    Task<List<Stop>> ReadStops(string[] owners) =>
        ReadBounded("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id collate "C" limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));

    async Task<Dictionary<string, Visit[]>> ReadVisits(List<Load> loads,
        Dictionary<string, Customer> customers, List<Stop> stops, Dictionary<string, string> facilities)
    {
        var stopsByLoad = stops.ToLookup(s => s.LoadId);
        var aliasPairs = loads.Where(l => l.CustomerId is not null && customers.ContainsKey(l.CustomerId))
            .SelectMany(l => stopsByLoad[l.Id].Where(s => facilities.ContainsKey(s.FacilityId))
                .Select(s => new FacilityPair(l.CustomerId!, s.FacilityId)))
            .Distinct().ToArray();
        var aliases = await AliasNames(aliasPairs);

        string? FacilityName(Stop stop, Customer? customer)
        {
            if (!facilities.TryGetValue(stop.FacilityId, out var facilityName))
                return null;
            return customer is not null &&
                aliases.TryGetValue(new FacilityPair(customer.Id, stop.FacilityId), out var alias)
                ? alias
                : facilityName;
        }

        return loads.ToDictionary(l => l.Id, l =>
        {
            var customer = l.CustomerId is string id ? customers.GetValueOrDefault(id) : null;
            return stopsByLoad[l.Id].Select(s => new Visit(s.Id, s.Sequence, FacilityName(s, customer))).ToArray();
        });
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
