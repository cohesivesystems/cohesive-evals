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

    public SearchView(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, bool routeOnly)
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
        await using var initialization = await sql.BeginTransactionAsync();
        // Serialize creation of the shared storage tables when both outputs initialize.
        await Execute("select pg_advisory_xact_lock(hashtext('public.builds'), hashtext('public.documents'))");
        await Execute("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
                primary key(scope,root));
            """);
        await initialization.CommitAsync();
    }

    async Task<Guid> Published() =>
        await Scalar("select id from builds where name=$1 and last_root is null", name)
            is Guid id ? id : throw new InvalidOperationException("No published view.");

    public async Task<T?> GetAsync<T>(string id) where T : class
    {
        var body = await Scalar("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return body switch
        {
            null => throw new InvalidOperationException("No published view."),
            string json => JsonSerializer.Deserialize<T>(json),
            _ => null
        };
    }

    async Task<object?> Scalar(string query, params object[] args)
    {
        await using var command = Command(query, args);
        return await command.ExecuteScalarAsync();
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

    async Task<ILookup<string, Visit>> ReadVisits(string[] owners,
        IReadOnlyDictionary<string, string> matchedCustomers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            """, owners, r =>
            {
                var owner = r.GetString(1);
                return (Id:r.GetString(0), Owner:owner, Sequence:r.GetInt32(2),
                    Facility:r.GetString(3), Customer:matchedCustomers.GetValueOrDefault(owner));
            });
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.Owner, s => new Visit(s.Id, s.Sequence,
                s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                    ? alias : names.GetValueOrDefault(s.Facility)));
    }

    sealed record Root(string Id, string Reference, string? CustomerId,
        string? CarrierId, string? EquipmentId);

    sealed record PrimaryUnit(string Id, string? TypeName);
    sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    async Task<EquipmentPage> Units(IReadOnlyList<Root> roots, string[] owners)
    {
        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var keys = DistinctKeys(roots.Select(r => r.EquipmentId).Concat(assignments.Select(a => a.EquipmentId)));
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        return new(roots.Where(r => r.EquipmentId != null)
                .Select(r => new PrimaryUnit(r.Id, Name(r.EquipmentId!))).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, Name(a.EquipmentId))).ToArray());
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var roots = new List<Root>();
        var rootQuery = routeOnly
            ? "select id,reference,customer_id from loads where id=any($1)"
            : "select id,reference,customer_id,carrier_id,equipment_id from loads where id=any($1)";
        await using (var command = Command(rootQuery, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                roots.Add(new Root(rows.GetString(0), rows.GetString(1), rows[2] as string,
                    routeOnly ? null : rows[3] as string, routeOnly ? null : rows[4] as string));
        }

        var owners = roots.Select(r => r.Id).ToArray();
        var customerKeys = DistinctKeys(roots.Select(r => r.CustomerId));
        var customers = (routeOnly
            ? await Read("select id,name from customers where id=any($1)", customerKeys,
                r => new Customer(r.GetString(0), r.GetString(1)))
            : await Read("select id,name,external_reference,manager_id from customers where id=any($1)", customerKeys,
                r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        Customer? MatchedCustomer(Root root) =>
            root.CustomerId == null ? null : customers.GetValueOrDefault(root.CustomerId);

        var matchedCustomers = roots.Where(r => MatchedCustomer(r) != null)
            .ToDictionary(r => r.Id, r => r.CustomerId!);
        var visits = await ReadVisits(owners, matchedCustomers);
        if (routeOnly)
        {
            var routes = roots.Select(r => new RouteDocument(r.Id, r.Reference,
                MatchedCustomer(r)?.Name, visits[r.Id].ToArray()));
            await Store(scope, ids, routes);
            return;
        }

        var carriers = (await Read("select id,name from carriers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var loads = new List<(string Id, string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? External)>();
        Dictionary<string, string> managers = [];
        foreach (var root in roots)
        {
            var carrier = root.CarrierId == null ? null : carriers.GetValueOrDefault(root.CarrierId);
            var customer = MatchedCustomer(root);
            loads.Add((root.Id, root.Reference, carrier?.Id, carrier?.Name,
                customer?.Id, customer?.Name, customer?.ExternalReference));
            if (customer?.ManagerId is string manager) managers[root.Id] = manager;
        }
        var managerNames = (await Read("""
            select id,name from account_managers where id=any($1)
            """, managers.Values.Distinct().ToArray(),
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var units = await Units(roots, owners);
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName));
        var shipmentRows = await Read("select id,load_id,name from shipments where load_id=any($1)", owners,
            r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipments = shipmentRows.OrderBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var events = (await Read("select id,load_id,name from tracking_events where load_id=any($1)", owners,
            r => new TrackingEvent(r.GetString(0), r.GetString(1), r.GetString(2))))
            .OrderBy(e => e.Id, StringComparer.Ordinal)
            .ToLookup(e => e.LoadId, e => new Item(e.Id, e.Name));
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Id, s => s.LoadId);
        var notes = (await Read("select id,shipment_id,name from dispatch_notes where shipment_id=any($1)",
            shipmentOwners.Keys.ToArray(), r => new DispatchNote(r.GetString(0), r.GetString(1), r.GetString(2))))
            .OrderBy(n => n.Id, StringComparer.Ordinal)
            .ToLookup(n => shipmentOwners[n.ShipmentId], n => new Item(n.Id, n.Name));
        var preferences = await Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Select(l => l.CarrierId));
        var documents = loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            primary.GetValueOrDefault(l.Id),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(), l.External
            , managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null
            , extra[l.Id].ToArray()
        ));
        await Store(scope, ids, documents);
    }

    async Task Store<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        var page = documents.ToArray();
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (page.Length > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(page));
    }
}
