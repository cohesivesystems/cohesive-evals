using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

using static SearchView;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly int size;
    readonly SearchView view;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.size = size;
        view = new SearchView(sql, db, name, size);
    }

    public Task InitializeAsync() => view.InitializeAsync();

    public Task BackfillAsync() => view.BackfillAsync(Replace);

    public Task<Document?> GetAsync(string id) => view.GetAsync<Document>(id);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await view.Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or EquipmentAssignment:
                var ids = DistinctKeys([Owner(before), Owner(after)]);
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = DistinctKeys([(before as DispatchNote)?.ShipmentId,
                    (after as DispatchNote)?.ShipmentId]);
                await RefreshOwners(scope, shipmentIds, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Facility f:
                await view.RefreshFacilityOwners(scope, f.Id, Replace);
                break;
            case FacilityAlias:
                await view.RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias, Replace);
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

    Task RefreshOwners(Guid scope, object key, string query) =>
        view.RefreshOwners(scope, key, query, Replace);

    static string? Owner(object? row) => row switch
    {
        null or Stop { Cancelled: true } => null,
        Stop s => s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """;
        var loads = new List<Load>();
        await using (var command = view.Command(roots, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                    OptionalText(rows, 3), OptionalText(rows, 4)));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await view.ReadStops(owners);
        Task<List<(string Owner, Item Value)>> ReadItems(string table) =>
            view.ReadBounded($"""select load_id,id,name from {table} where load_id=any($1) order by id collate "C" limit 101""",
                owners, r => (r.GetString(0), new Item(r.GetString(1), r.GetString(2))));
        var shipmentRows = await ReadItems("shipments");
        var shipments = shipmentRows.ToLookup(x => x.Owner, x => x.Value);
        var shipmentOwners = shipmentRows.ToDictionary(x => x.Value.Id, x => x.Owner);
        var events = (await ReadItems("tracking_events")).ToLookup(x => x.Owner, x => x.Value);
        var notes = (await view.ReadBounded("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1)
            order by id collate "C" limit 101
            """, shipmentOwners.Keys.ToArray(),
            r => (ShipmentId: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(x => shipmentOwners[x.ShipmentId], x => x.Value);
        var assignments = await view.ReadBounded("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var assignmentsByLoad = assignments.ToLookup(a => a.LoadId);

        var carriers = (await view.ReadBounded("select id,name from carriers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await view.ReadBounded("""
            select id,name,external_reference,manager_id from customers where id=any($1) limit 101
            """, DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), OptionalText(r, 2), OptionalText(r, 3))))
            .ToDictionary(c => c.Id);
        var managers = (await view.ReadBounded("select id,name from account_managers where id=any($1) limit 101",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id);
        var equipment = (await view.ReadBounded("select id,type_id from equipment where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await view.ReadBounded("select id,name from equipment_types where id=any($1) limit 101",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id);

        var visits = await view.ReadVisits(loads.Select(load => (load.Id, load.CustomerId)), stops,
            customers.Keys.ToHashSet(StringComparer.Ordinal));
        var preferences = await view.Names("preferences", customers.Keys);
        var profiles = await view.Names("profiles", carriers.Keys);
        string? TypeName(string? equipmentId) =>
            equipmentId is not null && equipment.TryGetValue(equipmentId, out var unit)
                ? types.GetValueOrDefault(unit.TypeId)?.Name
                : null;

        var documents = loads.Select(load =>
        {
            var customer = load.CustomerId is null ? null : customers.GetValueOrDefault(load.CustomerId);
            var manager = customer?.ManagerId is string managerId ? managers.GetValueOrDefault(managerId) : null;
            var carrier = load.CarrierId is null ? null : carriers.GetValueOrDefault(load.CarrierId);
            return new Document(load.Id, load.Reference, carrier?.Name, customer?.Name,
                TypeName(load.EquipmentId),
                customer is null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier is null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[load.Id],
                shipments[load.Id].ToArray(), events[load.Id].ToArray(),
                notes[load.Id].ToArray(), customer?.ExternalReference, manager?.Name,
                assignmentsByLoad[load.Id]
                    .Select(a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId))).ToArray());
        });
        await view.WriteDocuments(scope, ids, documents);
    }
}

public sealed class RouteSearch
{
    readonly NpgsqlConnection sql;
    readonly int size;
    readonly SearchView view;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.size = size;
        view = new SearchView(sql, db, name, size);
    }

    public Task InitializeAsync() => view.InitializeAsync();

    public Task BackfillAsync() => view.BackfillAsync(Replace);

    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync<RouteDocument>(id);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var row = after ?? before;
        if (row is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await view.Published();

        switch (row)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer customer:
                await view.RefreshOwners(scope, customer.Id, """
                    select id from loads where customer_id=$1 and id>$2 order by id limit $3
                    """, Replace);
                break;
            case Stop:
                var owners = DistinctKeys([
                    before is Stop { Cancelled: false } oldStop ? oldStop.LoadId : null,
                    after is Stop { Cancelled: false } newStop ? newStop.LoadId : null
                ]);
                foreach (var batch in owners.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility facility:
                await view.RefreshFacilityOwners(scope, facility.Id, Replace);
                break;
            case FacilityAlias:
                await view.RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias, Replace);
                break;
        }
        await change.CommitAsync();
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId)>();
        await using (var command = view.Command(
            "select id,reference,customer_id from loads where id=any($1)", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), OptionalText(rows, 2)));

        var stops = await view.ReadStops(loads.Select(load => load.Id).ToArray());
        var customers = (await view.ReadBounded(
            "select id,name from customers where id=any($1) limit 101",
            DistinctKeys(loads.Select(load => load.CustomerId)),
            row => (Id: row.GetString(0), Name: row.GetString(1))))
            .ToDictionary(customer => customer.Id, customer => customer.Name, StringComparer.Ordinal);
        var visits = await view.ReadVisits(loads.Select(load => (load.Id, load.CustomerId)), stops,
            customers.Keys.ToHashSet(StringComparer.Ordinal));
        var documents = loads.Select(load => new RouteDocument(load.Id, load.Reference,
            load.CustomerId is null ? null : customers.GetValueOrDefault(load.CustomerId), visits[load.Id]));
        await view.WriteDocuments(scope, ids, documents);
    }
}

internal sealed class SearchView(NpgsqlConnection sql, IMongoDatabase db, string name, int size)
{
    internal NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    internal async Task InitializeAsync()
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

    internal async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    internal async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var rows = await command.ExecuteReaderAsync();
        if (!await rows.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return rows.IsDBNull(0) ? null : JsonSerializer.Deserialize<T>(rows.GetString(0));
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

    internal async Task BackfillAsync(Func<Guid, string[], Task> replace)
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
            await replace(scope, ids);
            cursor = ids[^1];
            await Execute("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from builds where name=$1 and last_root is null", name);
        await Execute("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    internal Task RefreshFacilityOwners(Guid scope, string id, Func<Guid, string[], Task> replace) =>
        RefreshOwners(scope, id, """
            select distinct s.load_id from stops s join loads l on l.id=s.load_id
            where s.facility_id=$1 and s.load_id>$2 and not s.cancelled
            order by s.load_id limit $3
            """, replace);

    internal async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after,
        Func<Guid, string[], Task> replace)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => (alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var existing = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (existing.Length == 0)
            return;

        await RefreshOwners(scope, PairKeys(existing), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) as pair(customer_id text, facility_id text)
            join customers c on c.id=pair.customer_id
            join loads l on l.customer_id=c.id
            join stops s on s.load_id=l.id and s.facility_id=pair.facility_id
            where l.id>$2 and not s.cancelled order by l.id limit $3
            """, replace);
    }

    static string PairKeys(IEnumerable<(string CustomerId, string FacilityId)> pairs) =>
        JsonSerializer.Serialize(pairs.Select(pair => new
        {
            customer_id = pair.CustomerId,
            facility_id = pair.FacilityId
        }));

    internal async Task RefreshOwners(Guid scope, object key, string query, Func<Guid, string[], Task> replace)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, key, cursor, size);
            if (ids.Length == 0)
                return;
            await replace(scope, ids);
            cursor = ids[^1];
        }
    }

    async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
    }

    internal Task<List<T>> ReadBounded<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read) =>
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

    internal async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    internal static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    internal static string? OptionalText(NpgsqlDataReader row, int ordinal) =>
        row.IsDBNull(ordinal) ? null : row.GetString(ordinal);

    internal Task<List<Stop>> ReadStops(string[] owners) =>
        ReadBounded("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));

    internal async Task<Dictionary<string, Visit[]>> ReadVisits(
        IEnumerable<(string Id, string? CustomerId)> roots, List<Stop> stops, HashSet<string> matchedCustomers)
    {
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var stopsByLoad = stops.ToLookup(s => s.LoadId);
        var aliasPairs = (from load in roots
                          where load.CustomerId is not null && matchedCustomers.Contains(load.CustomerId)
                          from stop in stopsByLoad[load.Id]
                          where facilities.ContainsKey(stop.FacilityId)
                          select (load.CustomerId, stop.FacilityId)).Distinct().ToArray();
        var aliases = new Dictionary<(string CustomerId, string FacilityId), string>();
        if (aliasPairs.Length != 0)
        {
            var matches = await ReadBounded("""
                select a.customer_id,a.facility_id,a.name
                from facility_aliases a
                join jsonb_to_recordset($1::jsonb) as pair(customer_id text, facility_id text)
                    on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id
                limit 101
                """, PairKeys(aliasPairs), r => (Pair: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)));
            aliases = matches.ToDictionary(match => match.Pair, match => match.Name);
        }

        string? FacilityName(string? customerId, Stop stop)
        {
            if (!facilities.TryGetValue(stop.FacilityId, out var facilityName))
                return null;
            if (customerId is not null && aliases.TryGetValue((customerId, stop.FacilityId), out var alias))
                return alias;
            return facilityName;
        }

        return roots.ToDictionary(load => load.Id, load => stopsByLoad[load.Id]
            .Select(stop => new Visit(stop.Id, stop.Sequence, FacilityName(load.CustomerId, stop))).ToArray());
    }

    internal async Task WriteDocuments<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await Execute("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
    }
}
