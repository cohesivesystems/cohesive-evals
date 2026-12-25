using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private readonly SearchStore store;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        store = new SearchStore(sql, db, name, size, route: false);
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync();
    public Task<Document?> GetAsync(string id) => store.GetAsync<Document>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => store.ApplyAsync(before, after);
}

public sealed class RouteSearch
{
    private readonly SearchStore store;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        store = new SearchStore(sql, db, name, size, route: true);
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => store.GetAsync<RouteDocument>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => store.ApplyAsync(before, after);
}

internal sealed class SearchStore
{
    private readonly NpgsqlConnection sql;
    private readonly IMongoDatabase db;
    private readonly string name;
    private readonly int size;
    private readonly bool route;

    public SearchStore(NpgsqlConnection sql, IMongoDatabase db, string name, int size, bool route)
    {
        this.sql = sql;
        this.db = db;
        this.name = name;
        this.size = size;
        this.route = route;
    }

    public async Task InitializeAsync()
    {
        await Execute("""
            create table if not exists public.builds(
                id uuid primary key default gen_random_uuid(), name text not null, last_root text,
                route boolean not null default false);
            create unique index if not exists build_state on public.builds(name,route,(last_root is null));
            create table if not exists public.documents(
                scope uuid references public.builds on delete cascade, root text, body jsonb not null,
                primary key(scope,root));
            """);
    }

    public async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null and b.route=$3
            """, name, id, route);
        var body = await command.ExecuteScalarAsync();
        return body switch
        {
            string json => JsonSerializer.Deserialize<T>(json),
            DBNull => null,
            _ => throw new InvalidOperationException("No published view.")
        };
    }

    public async Task BackfillAsync()
    {
        // A null cursor denotes a published generation. Empty text precedes every source ID.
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
            await Execute("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from builds where name=$1 and last_root is null and route=$2", name, route);
        await Execute("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var image = after ?? before;
        if (route && image is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        await using var published = Command(
            "select id from builds where name=$1 and last_root is null and route=$2", name, route);
        if (await published.ExecuteScalarAsync() is not Guid scope)
            throw new InvalidOperationException("No published view.");

        switch (image)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent or Stop or EquipmentAssignment:
                var ids = new[] { before, after }.OfType<object>()
                    .Where(row => row is not Stop { Cancelled: true })
                    .Select(Owner).Distinct(StringComparer.Ordinal);
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = DistinctKeys(new[] { before as DispatchNote, after as DispatchNote }
                    .Select(note => note?.ShipmentId));
                await RefreshOwners(scope, shipmentIds, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Facility facility:
                await RefreshOwners(scope, facility.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and not s.cancelled and l.id>$2 order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
                break;
            case EquipmentType type:
                await RefreshOwners(scope, type.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2
                    union
                    select l.id from equipment e
                    join equipment_assignments a on a.equipment_id=e.id
                    join loads l on l.id=a.load_id
                    where e.type_id=$1 and a.load_id>$2
                    order by id limit $3
                    """);
                break;
            case Equipment equipment:
                await RefreshOwners(scope, equipment.Id, """
                    select id from loads where equipment_id=$1 and id>$2
                    union
                    select l.id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id=$1 and a.load_id>$2
                    order by id limit $3
                    """);
                break;
            case AccountManager manager:
                await RefreshOwners(scope, manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Carrier carrier:
                await Direct("carrier_id", carrier.Id);
                break;
            case Customer customer:
                await Direct("customer_id", customer.Id);
                break;
            case Profile profile:
                await RefreshOwners(scope, profile.Id, """
                    select l.id from carriers c join loads l on l.carrier_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences preferences:
                await RefreshOwners(scope, preferences.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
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

    private static string Owner(object row) => row switch
    {
        Stop stop => stop.LoadId,
        Shipment shipment => shipment.LoadId,
        TrackingEvent trackingEvent => trackingEvent.LoadId,
        EquipmentAssignment assignment => assignment.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    private async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => new FacilityPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await MongoNames("facilities", pairs.Select(pair => pair.FacilityId));
        var resolved = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (resolved.Length == 0)
            return;

        await RefreshOwners(scope, JsonSerializer.Serialize(resolved), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) as pair("CustomerId" text,"FacilityId" text)
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            join stops s on s.load_id=l.id and s.facility_id=pair."FacilityId"
            where not s.cancelled and l.id>$2 order by l.id limit $3
            """);
    }

    private async Task RefreshOwners(Guid scope, object key, string query)
    {
        var cursor = "";
        while (true)
        {
            var ids = await Keys(query, key, cursor, size);
            if (ids.Length == 0)
                return;

            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    private async Task Replace(Guid scope, string[] ids)
    {
        if (route)
        {
            await ReplaceRoutes(scope, ids);
            return;
        }

        var loads = await Read("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, [(object)ids], row => new Load(row.GetString(0), row.GetString(1),
                OptionalText(row, 2), OptionalText(row, 3), OptionalText(row, 4)));

        var carriers = await SqlNames("carriers", DistinctKeys(loads.Select(load => load.CarrierId)));
        var customers = (await ReadBounded("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctKeys(loads.Select(load => load.CustomerId)), row => new Customer(row.GetString(0),
                row.GetString(1), OptionalText(row, 2), OptionalText(row, 3))))
            .ToDictionary(customer => customer.Id, StringComparer.Ordinal);
        var owners = loads.Select(load => load.Id).ToArray();
        var assignments = await ReadBounded("""
            select id,load_id,equipment_id from equipment_assignments
            where load_id=any($1) order by id collate "C"
            """, owners, row => new EquipmentAssignment(row.GetString(0), row.GetString(1), row.GetString(2)));
        var assignmentsByLoad = assignments.ToLookup(assignment => assignment.LoadId, StringComparer.Ordinal);
        var equipmentKeys = DistinctKeys(loads.Select(load => load.EquipmentId)
            .Concat(assignments.Select(assignment => assignment.EquipmentId)));
        var equipment = await SqlNames("equipment", equipmentKeys, "type_id");
        var equipmentTypes = await SqlNames("equipment_types", DistinctKeys(equipment.Values));
        var managers = await SqlNames("account_managers", DistinctKeys(customers.Values.Select(c => c.ManagerId)));

        var visits = await ReadVisits(loads, owners, customers);
        var shipments = await ReadItems("shipments", owners);
        var events = await ReadItems("tracking_events", owners);
        var notes = await ReadItems("dispatch_notes",
            shipments.SelectMany(group => group).Select(shipment => shipment.Id).ToArray(), "shipment_id");
        var preferences = await MongoNames("preferences", customers.Keys);
        var profiles = await MongoNames("profiles", carriers.Keys);

        var documents = loads.Select(load =>
        {
            var carrierName = Match(carriers, load.CarrierId);
            var customer = Match(customers, load.CustomerId);
            return new Document(load.Id, load.Reference, carrierName, customer?.Name,
                EquipmentTypeName(load.EquipmentId), Match(preferences, customer?.Id),
                carrierName is null ? null : Match(profiles, load.CarrierId),
                visits[load.Id].ToArray(), shipments[load.Id].ToArray(), events[load.Id].ToArray(),
                shipments[load.Id].SelectMany(shipment => notes[shipment.Id])
                    .OrderBy(note => note.Id, StringComparer.Ordinal).ToArray(),
                customer?.ExternalReference, Match(managers, customer?.ManagerId),
                assignmentsByLoad[load.Id].Select(assignment => new AssignedUnit(
                    assignment.Id, assignment.EquipmentId, EquipmentTypeName(assignment.EquipmentId))).ToArray());
        });
        await Save(scope, ids, owners, documents);

        string? EquipmentTypeName(string? equipmentId) => Match(equipmentTypes, Match(equipment, equipmentId));
    }

    private async Task ReplaceRoutes(Guid scope, string[] ids)
    {
        var loads = await Read("""
            select id,reference,customer_id from loads where id=any($1)
            """, [ids], row => new Load(row.GetString(0), row.GetString(1), null, OptionalText(row, 2), null));
        var customers = await SqlNames("customers", DistinctKeys(loads.Select(load => load.CustomerId)));
        var owners = loads.Select(load => load.Id).ToArray();
        var visits = await ReadVisits(loads, owners, customers);
        var documents = loads.Select(load => new RouteDocument(
            load.Id, load.Reference, Match(customers, load.CustomerId), visits[load.Id].ToArray()));
        await Save(scope, ids, owners, documents);
    }

    private async Task<ILookup<string, Visit>> ReadVisits<T>(Load[] loads, string[] owners,
        Dictionary<string, T> customers)
    {
        var stops = await ReadBounded("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled order by sequence,id
            """, owners, row => new Stop(row.GetString(0), row.GetString(1), row.GetInt32(2), row.GetString(3)));
        var facilities = await MongoNames("facilities", stops.Select(stop => stop.FacilityId));
        var customerByLoad = loads.Where(load => load.CustomerId is not null && customers.ContainsKey(load.CustomerId))
            .ToDictionary(load => load.Id, load => load.CustomerId!, StringComparer.Ordinal);
        var pairs = stops.Where(stop => customerByLoad.ContainsKey(stop.LoadId) && facilities.ContainsKey(stop.FacilityId))
            .Select(stop => new FacilityPair(customerByLoad[stop.LoadId], stop.FacilityId)).Distinct().ToArray();

        var aliases = new Dictionary<FacilityPair, string>();
        if (pairs.Length > 0)
        {
            var rows = await Read("""
                select a.customer_id,a.facility_id,a.name
                from unnest($1::text[], $2::text[]) as pair(customer_id,facility_id)
                join facility_aliases a on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id
                limit 101
                """, [pairs.Select(pair => pair.CustomerId).ToArray(), pairs.Select(pair => pair.FacilityId).ToArray()],
                row => (Pair: new FacilityPair(row.GetString(0), row.GetString(1)), Name: row.GetString(2)),
                bounded: true);
            aliases = rows.ToDictionary(row => row.Pair, row => row.Name);
        }

        return stops.ToLookup(stop => stop.LoadId, stop =>
        {
            var facilityName = facilities.GetValueOrDefault(stop.FacilityId);
            if (customerByLoad.TryGetValue(stop.LoadId, out var customerId) &&
                aliases.TryGetValue(new FacilityPair(customerId, stop.FacilityId), out var alias))
                facilityName = alias;
            return new Visit(stop.Id, stop.Sequence, facilityName);
        }, StringComparer.Ordinal);
    }

    private async Task<ILookup<string, Item>> ReadItems(string table, string[] owners, string ownerColumn = "load_id") =>
        (await ReadBounded($"select {ownerColumn},id,name from {table} where {ownerColumn}=any($1) order by id collate \"C\"",
            owners, row => (Owner: row.GetString(0), Item: new Item(row.GetString(1), row.GetString(2)))))
        .ToLookup(row => row.Owner, row => row.Item, StringComparer.Ordinal);

    private async Task Save<T>(Guid scope, string[] ids, string[] owners, IEnumerable<T> documents)
    {
        var missing = ids.Except(owners, StringComparer.Ordinal).ToArray();
        if (missing.Length > 0)
            await Execute("delete from documents where scope=$1 and root=any($2)", scope, missing);

        if (owners.Length > 0)
            await Execute("""
                INSERT INTO documents (scope, root, body)
                select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) as items(doc)
                on conflict(scope,root) do update set body=excluded.body
                """, scope, JsonSerializer.Serialize(documents));
    }

    private NpgsqlCommand Command(string query, params object[] values)
    {
        var command = new NpgsqlCommand(query, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    private async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
    }

    private Task<string[]> Keys(string query, params object[] args) =>
        Read(query, args, row => row.GetString(0));

    private Task<T[]> ReadBounded<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map) =>
        keys.Length == 0 ? Task.FromResult(Array.Empty<T>()) : Read(query + " limit 101", [keys], map, bounded: true);

    private async Task<T[]> Read<T>(string query, object[] args, Func<NpgsqlDataReader, T> map, bool bounded = false)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        var result = new List<T>();
        while (await rows.ReadAsync())
        {
            if (bounded && result.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    private async Task<Dictionary<string, string>> SqlNames(string table, string[] keys, string column = "name") =>
        (await ReadBounded($"select id,{column} from {table} where id=any($1)", keys,
            row => (Id: row.GetString(0), Value: row.GetString(1))))
        .ToDictionary(row => row.Id, row => row.Value, StringComparer.Ordinal);

    private async Task<Dictionary<string, string>> MongoNames(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];

        var filter = Builders<Item>.Filter.In(item => item.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(item => item.Id, item => item.Name, StringComparer.Ordinal);
    }

    private static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    private static string? OptionalText(NpgsqlDataReader row, int ordinal) =>
        row.IsDBNull(ordinal) ? null : row.GetString(ordinal);

    private static T? Match<T>(Dictionary<string, T> values, string? key) where T : class =>
        key is null ? null : values.GetValueOrDefault(key);

    private readonly record struct FacilityPair(string CustomerId, string FacilityId);
}
