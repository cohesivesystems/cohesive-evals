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

internal sealed class SearchView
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

    public async Task<TDocument?> GetAsync<TDocument>(string id) where TDocument : class
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw new InvalidOperationException("No published view.");
        return body is string json ? JsonSerializer.Deserialize<TDocument>(json) : null;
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

    const string Visible = " and not s.cancelled";

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var image = after ?? before;
        if (routeOnly && image is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        if (await RefreshDerived(before, after, ids => Replace(scope, ids)))
        {
            await change.CommitAsync();
            return;
        }
        switch (image)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent
                :
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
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

    // Resolve changes whose effective keys depend on filtering, a composite
    // relationship or a union of paths. The caller owns the whole transaction.
    async Task<bool> RefreshDerived<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
    {
        object?[] images = [before, after];
        string query;
        object[] args;
        object? change = after ?? before;
        switch (change)
        {
            case Stop:
                var owners = images.OfType<Stop>()
                    .Where(s => !s.Cancelled)
                    .Select(s => s.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var page in owners.Chunk(size)) await refresh(page);
                return true;
            case Facility f:
                query = "select distinct s.load_id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$1" + Visible;
                args = [f.Id];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct s.load_id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + Visible;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct().Chunk(size))
                    await refresh(page);
                return true;
            case Equipment or EquipmentType:
                var units = change is EquipmentType
                    ? "select id from equipment where type_id=$1" : "select $1::text";
                query = $"""
                    with units(id) as ({units})
                    select id as root from loads where equipment_id in (select id from units)
                    union select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units)
                    """;
                args = [change is Equipment e ? e.Id : ((EquipmentType)change).Id];
                break;
            case DispatchNote:
                query = "select distinct s.load_id as root from shipments s join loads l on l.id=s.load_id where s.id=any($1)";
                args = [images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray()];
                break;
            default:
                return false;
        }
        var cursor = "";
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>$2 order by root limit $3",
                [args[0], cursor, size, .. args.Skip(1)]);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }
    async Task<List<T>> ReadRelated<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read) =>
        keys.Length == 0 ? [] : await ReadBounded(query, keys, read);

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

    readonly record struct AliasPair(string CustomerId, string FacilityId);

    const string AliasPairsSql = """
        jsonb_to_recordset($1::jsonb) as p("CustomerId" text, "FacilityId" text)
        """;

    async Task<Dictionary<AliasPair, string>> AliasNames(IEnumerable<AliasPair> requestedPairs)
    {
        var pairs = requestedPairs.Distinct().ToArray();
        if (pairs.Length == 0)
            return [];
        var aliases = await ReadBounded($"""
            select a.customer_id,a.facility_id,a.name from {AliasPairsSql}
            join facility_aliases a on a.customer_id=p."CustomerId" and a.facility_id=p."FacilityId"
            limit 101
            """, JsonSerializer.Serialize(pairs),
            r => (Pair: new AliasPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)));
        return aliases.ToDictionary(a => a.Pair, a => a.Name);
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

    async Task<Dictionary<string, Customer>> ReadCustomers(List<Load> loads)
    {
        var customers = await ReadRelated(
            routeOnly
                ? "select id,name from customers where id=any($1) limit 101"
                : "select id,name,external_reference,manager_id from customers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CustomerId)),
            r => routeOnly
                ? new Customer(r.GetString(0), r.GetString(1))
                : new Customer(r.GetString(0), r.GetString(1), OptionalText(r, 2), OptionalText(r, 3)));
        return customers.ToDictionary(c => c.Id);
    }

    async Task<Dictionary<string, Visit[]>> ReadVisits(
        List<Load> loads, List<Stop> stops, Dictionary<string, Customer> customers)
    {
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var stopsByLoad = stops.ToLookup(s => s.LoadId);
        var aliases = await AliasNames(
            from load in loads
            where load.CustomerId is not null && customers.ContainsKey(load.CustomerId)
            from stop in stopsByLoad[load.Id]
            where facilities.ContainsKey(stop.FacilityId)
            select new AliasPair(load.CustomerId!, stop.FacilityId));

        return loads.ToDictionary(load => load.Id, load =>
        {
            var customer = Lookup(customers, load.CustomerId);
            return stopsByLoad[load.Id].Select(stop =>
            {
                if (!facilities.TryGetValue(stop.FacilityId, out var facilityName))
                    return new Visit(stop.Id, stop.Sequence, null);
                if (customer is not null &&
                    aliases.TryGetValue(new AliasPair(customer.Id, stop.FacilityId), out var alias))
                    facilityName = alias;
                return new Visit(stop.Id, stop.Sequence, facilityName);
            }).ToArray();
        });
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        await using (var command = Command(routeOnly
            ? "select id,reference,customer_id from loads where id=any($1)"
            : """
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(routeOnly
                    ? new Load(rows.GetString(0), rows.GetString(1), null, OptionalText(rows, 2), null)
                    : new Load(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                        OptionalText(rows, 3), OptionalText(rows, 4)));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await ReadRelated("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id collate "C" limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        if (routeOnly)
        {
            var routeCustomers = await ReadCustomers(loads);
            var routeVisits = await ReadVisits(loads, stops, routeCustomers);
            var routes = loads.Select(load => new RouteDocument(
                load.Id, load.Reference, Lookup(routeCustomers, load.CustomerId)?.Name, routeVisits[load.Id]));
            await WriteDocuments(scope, ids, routes);
            return;
        }

        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await ReadRelated($"""select load_id,id,name from {table} where load_id=any($1) order by id collate "C" limit 101""",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadRelated("""
            select id,load_id,name from shipments where load_id=any($1) order by id collate "C" limit 101
            """, owners, r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipmentsByLoad = shipments.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var shipmentOwners = shipments.ToDictionary(s => s.Id, s => s.LoadId, StringComparer.Ordinal);
        var events = await ReadItems("tracking_events");
        var notes = (await ReadRelated("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1)
            order by id collate "C" limit 101
            """, shipmentOwners.Keys.ToArray(),
            r => (Owner: shipmentOwners[r.GetString(0)], Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(note => note.Owner, note => note.Value);
        var carriers = (await ReadRelated("select id,name from carriers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var customers = await ReadCustomers(loads);
        var managers = (await ReadRelated("select id,name from account_managers where id=any($1) limit 101",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1))))
            .ToDictionary(m => m.Id);
        var assignments = await ReadRelated("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var assignmentsByLoad = assignments.ToLookup(a => a.LoadId);
        var equipment = (await ReadRelated("select id,type_id from equipment where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id);
        var types = (await ReadRelated("select id,name from equipment_types where id=any($1) limit 101",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1))))
            .ToDictionary(t => t.Id);
        string? TypeName(string? equipmentId) =>
            Lookup(types, Lookup(equipment, equipmentId)?.TypeId)?.Name;
        var visits = await ReadVisits(loads, stops, customers);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var documents = loads.Select(load =>
        {
            var carrier = Lookup(carriers, load.CarrierId);
            var customer = Lookup(customers, load.CustomerId);
            var additionalEquipment = assignmentsByLoad[load.Id]
                .Select(a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId))).ToArray();
            return new Document(load.Id, load.Reference, carrier?.Name, customer?.Name, TypeName(load.EquipmentId),
                Lookup(preferences, customer?.Id), Lookup(profiles, carrier?.Id),
                visits[load.Id], shipmentsByLoad[load.Id].ToArray(), events[load.Id].ToArray(),
                notes[load.Id].ToArray(), customer?.ExternalReference,
                Lookup(managers, customer?.ManagerId)?.Name, additionalEquipment);
        });
        await WriteDocuments(scope, ids, documents);
    }

    async Task WriteDocuments<TDocument>(Guid scope, string[] ids, IEnumerable<TDocument> documents)
    {
        var replacements = documents.ToArray();
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (replacements.Length > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(replacements));
    }
}
