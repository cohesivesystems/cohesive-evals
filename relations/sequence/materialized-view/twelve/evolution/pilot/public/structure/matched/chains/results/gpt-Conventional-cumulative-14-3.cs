using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly SearchView view;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        view = new SearchView(sql, db, name, size, routeOnly: false);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync<Document>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

public sealed class RouteSearch
{
    readonly SearchView view;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        view = new SearchView(sql, db, name, size, routeOnly: true);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync<RouteDocument>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

sealed class SearchView
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;
    readonly bool routeOnly;

    public SearchView(NpgsqlConnection sql, IMongoDatabase db, string name, int size, bool routeOnly)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.db = db;
        this.routeOnly = routeOnly;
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
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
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
        await using var remove = Command("delete from builds where name=$1 and last_root is null", name);
        await remove.ExecuteNonQueryAsync();
        await using var cutover = Command("update builds set last_root=null where id=$1", scope);
        await cutover.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var image = after ?? before;
        if (routeOnly && image is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (image)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or EquipmentAssignment:
                var ids = DistinctKeys(new object?[] { before, after }.OfType<object>().Select(Owner));
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = DistinctKeys(new[]
                {
                    (before as DispatchNote)?.ShipmentId,
                    (after as DispatchNote)?.ShipmentId
                });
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
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2
                    union
                    select a.load_id from equipment e
                    join equipment_assignments a on a.equipment_id=e.id
                    join loads l on l.id=a.load_id
                    where e.type_id=$1 and a.load_id>$2
                    order by 1 limit $3
                    """);
                break;
            case AccountManager manager:
                await RefreshOwners(scope, manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from loads where equipment_id=$1 and id>$2
                    union
                    select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id=$1 and a.load_id>$2
                    order by 1 limit $3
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
            .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
        var existing = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
        if (existing.Length == 0)
            return;

        await RefreshOwners(scope, existing.Select(p => p.CustomerId).ToArray(), """
            select distinct l.id
            from unnest($1::text[], $4::text[]) as pair(customer_id,facility_id)
            join customers c on c.id=pair.customer_id
            join loads l on l.customer_id=c.id
            join stops s on s.load_id=l.id and s.facility_id=pair.facility_id
            where l.id>$2 and not s.cancelled order by l.id limit $3
            """, existing.Select(p => p.FacilityId).ToArray());
    }

    async Task RefreshOwners(Guid scope, object key, string query, string[]? facilityKeys = null)
    {
        string cursor = "";
        while (true)
        {
            var ids = facilityKeys is null
                ? await Keys(query, key, cursor, size)
                : await Keys(query, key, cursor, size, facilityKeys);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    async Task<List<T>> ReadRelated<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read,
        string[]? facilityKeys = null)
    {
        List<T> items = [];
        if (keys.Length == 0)
            return items;
        await using var command = facilityKeys is null
            ? Command(query, (object)keys)
            : Command(query, keys, facilityKeys);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name, StringComparer.Ordinal);
    }

    static string? OptionalText(NpgsqlDataReader row, int index) =>
        row.IsDBNull(index) ? null : row.GetString(index);

    async Task Replace(Guid scope, string[] ids)
    {
        var roots = routeOnly
            ? "select id,reference,customer_id from loads where id=any($1)"
            : "select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)";
        var loads = new List<Load>();
        await using (var command = Command(roots, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(routeOnly
                    ? new Load(rows.GetString(0), rows.GetString(1), null, OptionalText(rows, 2), null)
                    : new Load(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                        OptionalText(rows, 3), OptionalText(rows, 4)));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await ReadRelated("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));

        var customerQuery = routeOnly
            ? "select id,name from customers where id=any($1) limit 101"
            : "select id,name,external_reference,manager_id from customers where id=any($1) limit 101";
        var customers = (await ReadRelated(customerQuery, DistinctKeys(loads.Select(l => l.CustomerId)),
            r => routeOnly
                ? new Customer(r.GetString(0), r.GetString(1))
                : new Customer(r.GetString(0), r.GetString(1), OptionalText(r, 2), OptionalText(r, 3))))
            .ToDictionary(c => c.Id, StringComparer.Ordinal);
        var visits = await ReadVisits(loads, stops, customers);

        if (routeOnly)
        {
            var routes = loads.Select(l => new RouteDocument(l.Id, l.Reference,
                l.CustomerId is null ? null : customers.GetValueOrDefault(l.CustomerId)?.Name, visits[l.Id]));
            await WriteDocuments(scope, ids, routes);
            return;
        }

        await ReplaceMainDocuments(scope, ids, loads, owners, customers, visits);
    }

    async Task ReplaceMainDocuments(Guid scope, string[] ids, List<Load> loads, string[] owners,
        Dictionary<string, Customer> customers, Dictionary<string, Visit[]> visits)
    {
        var carriers = (await ReadRelated("select id,name from carriers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id, StringComparer.Ordinal);
        var managers = (await ReadRelated("select id,name from account_managers where id=any($1) limit 101",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1))))
            .ToDictionary(m => m.Id, StringComparer.Ordinal);
        var assignments = await ReadRelated("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var equipment = (await ReadRelated("select id,type_id from equipment where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id, StringComparer.Ordinal);
        var equipmentTypes = (await ReadRelated("select id,name from equipment_types where id=any($1) limit 101",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)), r => new EquipmentType(r.GetString(0), r.GetString(1))))
            .ToDictionary(t => t.Id, StringComparer.Ordinal);

        string? TypeName(string? equipmentId) =>
            equipmentId is not null && equipment.TryGetValue(equipmentId, out var unit)
                ? equipmentTypes.GetValueOrDefault(unit.TypeId)?.Name
                : null;

        var additionalEquipment = assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
            .ToLookup(a => a.LoadId, a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)),
                StringComparer.Ordinal);

        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await ReadRelated($"select load_id,id,name from {table} where load_id=any($1) limit 101",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .OrderBy(x => x.Value.Id, StringComparer.Ordinal)
                .ToLookup(x => x.Owner, x => x.Value, StringComparer.Ordinal);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var shipmentOwners = shipments.SelectMany(group => group.Select(item => (item.Id, LoadId: group.Key)))
            .ToDictionary(shipment => shipment.Id, shipment => shipment.LoadId, StringComparer.Ordinal);
        var notes = (await ReadRelated("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1) limit 101
            """, shipmentOwners.Keys.ToArray(), r => (ShipmentId: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .OrderBy(note => note.Value.Id, StringComparer.Ordinal)
            .ToLookup(note => shipmentOwners[note.ShipmentId], note => note.Value, StringComparer.Ordinal);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        var documents = loads.Select(l =>
        {
            var customer = l.CustomerId is null ? null : customers.GetValueOrDefault(l.CustomerId);
            var manager = customer?.ManagerId is string managerId ? managers.GetValueOrDefault(managerId) : null;
            var carrier = l.CarrierId is null ? null : carriers.GetValueOrDefault(l.CarrierId);
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                customer is null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier is null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[l.Id], shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                customer?.ExternalReference, manager?.Name, additionalEquipment[l.Id].ToArray());
        });
        await WriteDocuments(scope, ids, documents);
    }

    async Task<Dictionary<string, Visit[]>> ReadVisits(List<Load> loads, List<Stop> stops,
        Dictionary<string, Customer> customers)
    {
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var stopsByOwner = stops.ToLookup(s => s.LoadId, StringComparer.Ordinal);
        var aliasPairs = (from load in loads
                          where load.CustomerId is not null && customers.ContainsKey(load.CustomerId)
                          from stop in stopsByOwner[load.Id]
                          where facilities.ContainsKey(stop.FacilityId)
                          select (CustomerId: load.CustomerId!, stop.FacilityId)).Distinct().ToArray();
        var aliases = (await ReadRelated("""
            select a.customer_id,a.facility_id,a.name
            from unnest($1::text[], $2::text[]) as pair(customer_id,facility_id)
            join facility_aliases a on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id
            limit 101
            """, aliasPairs.Select(p => p.CustomerId).ToArray(),
            r => (CustomerId: r.GetString(0), FacilityId: r.GetString(1), Name: r.GetString(2)),
            aliasPairs.Select(p => p.FacilityId).ToArray()))
            .ToDictionary(a => (a.CustomerId, a.FacilityId), a => a.Name);

        return loads.ToDictionary(l => l.Id, l =>
        {
            var customer = l.CustomerId is null ? null : customers.GetValueOrDefault(l.CustomerId);
            return stopsByOwner[l.Id].Select(stop =>
            {
                var facilityName = facilities.GetValueOrDefault(stop.FacilityId);
                if (customer is not null && aliases.TryGetValue((customer.Id, stop.FacilityId), out var alias))
                    facilityName = alias;
                return new Visit(stop.Id, stop.Sequence, facilityName);
            }).ToArray();
        }, StringComparer.Ordinal);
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
