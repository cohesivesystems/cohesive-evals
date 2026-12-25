using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly SearchView view;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        view = new(sql, db, name, size, routeOnly: false);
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
        view = new(sql, db, name, size, routeOnly: true);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync<RouteDocument>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

internal sealed class SearchView(
    NpgsqlConnection sql, IMongoDatabase db, string name, int size, bool routeOnly)
{
    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    public Task InitializeAsync() => Execute("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
            primary key(scope,root));
        """);

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b
            left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return await command.ExecuteScalarAsync() switch
        {
            string json => JsonSerializer.Deserialize<T>(json),
            DBNull => null,
            _ => throw new InvalidOperationException("No published view.")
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
                await RefreshRoots(DistinctKeys(new object?[] { before, after }.OfType<object>().Select(Owner)));
                break;
            case DispatchNote:
                var shipmentIds = DistinctKeys(new[] { before, after }.OfType<DispatchNote>()
                    .Select(note => note.ShipmentId));
                await RefreshRoots(await Keys("""
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1)
                    """, (object)shipmentIds));
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and not s.cancelled and l.id>$2 order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                var pairs = new[] { before, after }.OfType<FacilityAlias>()
                    .Select(a => new AliasPair(a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
                var existingPairs = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
                if (existingPairs.Length > 0)
                    await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), $"""
                        select distinct l.id from {AliasPairsSql}
                        join customers c on c.id=p."CustomerId"
                        join loads l on l.customer_id=c.id
                        join stops s on s.load_id=l.id and s.facility_id=p."FacilityId" and not s.cancelled
                        where l.id>$2 order by l.id limit $3
                        """);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e
                    join loads l on l.equipment_id=e.id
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
                    select l.id from equipment_assignments a
                    join loads l on l.id=a.load_id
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

        async Task RefreshRoots(string[] ids)
        {
            foreach (var batch in ids.Chunk(size))
                await Replace(scope, batch);
        }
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

    readonly record struct AliasPair(string CustomerId, string FacilityId);

    const string AliasPairsSql = """
        jsonb_to_recordset($1::jsonb) as p("CustomerId" text, "FacilityId" text)
        """;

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

    async Task<ILookup<string, Visit>> ReadVisits(
        string[] owners, IReadOnlyDictionary<string, Customer> customers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var names = await Names("facilities", stops.Select(s => s.FacilityId));
        var pairs = stops.Where(s => customers.ContainsKey(s.LoadId) && names.ContainsKey(s.FacilityId))
            .Select(s => new AliasPair(customers[s.LoadId].Id, s.FacilityId)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.CustomerId).ToArray(),
            r => (Key: new AliasPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.FacilityId).ToArray())).ToDictionary(a => a.Key, a => a.Name);

        string? FacilityName(Stop stop) =>
            customers.TryGetValue(stop.LoadId, out var customer)
                && aliases.TryGetValue(new AliasPair(customer.Id, stop.FacilityId), out var alias)
                    ? alias : names.GetValueOrDefault(stop.FacilityId);

        return stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacilityName(s)));
    }

    async Task Replace(Guid scope, string[] ids)
    {
        List<Load> roots = [];
        var query = routeOnly
            ? "select id,reference,customer_id from loads where id=any($1)"
            : "select id,reference,customer_id,carrier_id,equipment_id from loads where id=any($1)";
        await using var command = Command(query, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                roots.Add(new Load(rows.GetString(0), rows.GetString(1), routeOnly ? null : rows[3] as string,
                    rows[2] as string, routeOnly ? null : rows[4] as string));
        }

        var owners = roots.Select(l => l.Id).ToArray();
        var customers = (await Read(routeOnly
                ? "select id,name from customers where id=any($1)"
                : "select id,name,external_reference,manager_id from customers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1),
                routeOnly ? null : r[2] as string, routeOnly ? null : r[3] as string))).ToDictionary(c => c.Id);
        var customerByLoad = roots.Where(l => l.CustomerId is string id && customers.ContainsKey(id))
            .ToDictionary(l => l.Id, l => customers[l.CustomerId!]);
        var visits = await ReadVisits(owners, customerByLoad);

        var body = routeOnly
            ? JsonSerializer.Serialize(roots.Select(l => new RouteDocument(l.Id, l.Reference,
                customerByLoad.GetValueOrDefault(l.Id)?.Name, visits[l.Id].ToArray())))
            : JsonSerializer.Serialize(await MainDocuments(roots, owners, customerByLoad, visits));
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (roots.Count > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, body);
    }

    async Task<Document[]> MainDocuments(
        List<Load> roots, string[] owners, Dictionary<string, Customer> customers, ILookup<string, Visit> visits)
    {
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var managerNames = (await Read("select id,name from account_managers where id=any($1)",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);

        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var units = (await Read("select id,type_id from equipment where id=any($1)",
            DistinctKeys(roots.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            DistinctKeys(units.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? TypeName(string? id) =>
            id != null && units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;

        var additional = assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
            .ToLookup(a => a.LoadId, a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)));
        var shipments = await ReadItems("shipments", "load_id", owners);
        var events = await ReadItems("tracking_events", "load_id", owners);
        var notes = await ReadItems("dispatch_notes", "shipment_id", shipments.Select(s => s.Value.Id).ToArray());
        var shipmentOwners = shipments.ToDictionary(s => s.Value.Id, s => s.Owner);
        var notesByLoad = notes.ToLookup(n => shipmentOwners[n.Owner], n => n.Value);
        var shipmentsByLoad = shipments.ToLookup(s => s.Owner, s => s.Value);
        var eventsByLoad = events.ToLookup(e => e.Owner, e => e.Value);
        var preferences = await Names("preferences", customers.Values.Select(c => c.Id));
        var profiles = await Names("profiles", carriers.Keys);

        return roots.Select(l =>
        {
            var customer = customers.GetValueOrDefault(l.Id);
            var carrier = l.CarrierId == null ? null : carriers.GetValueOrDefault(l.CarrierId);
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                customer == null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier == null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[l.Id].ToArray(), shipmentsByLoad[l.Id].ToArray(), eventsByLoad[l.Id].ToArray(),
                notesByLoad[l.Id].ToArray(), customer?.ExternalReference,
                customer?.ManagerId is string manager ? managerNames.GetValueOrDefault(manager) : null,
                additional[l.Id].ToArray());
        }).ToArray();
    }

    async Task<(string Owner, Item Value)[]> ReadItems(string table, string ownerColumn, string[] owners)
    {
        var items = await Read($"select {ownerColumn},id,name from {table} where {ownerColumn}=any($1)",
            owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2))));
        return items.OrderBy(i => i.Value.Id, StringComparer.Ordinal).ToArray();
    }
}
