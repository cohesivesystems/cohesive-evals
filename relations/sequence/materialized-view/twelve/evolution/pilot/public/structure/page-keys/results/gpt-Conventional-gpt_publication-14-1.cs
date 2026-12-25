using System.Text.Json;
using MongoDB.Driver;
using Npgsql;
using static SearchSession;

public sealed class Search : ISearch
{
    readonly SearchSession session;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        session = new SearchSession(sql, db, name, size, Replace);
    }

    public Task InitializeAsync() => session.InitializeAsync();
    public Task BackfillAsync() => session.BackfillAsync();
    public Task<Document?> GetAsync(string id) => session.GetAsync<Document>(id);

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        session.ApplyAsync(scope => Refresh(scope, before, after));

    async Task Refresh<T>(Guid scope, T? before, T? after) where T : class
    {
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop:
                await session.RefreshStops(scope, before as Stop, after as Stop);
                break;
            case Shipment or TrackingEvent or EquipmentAssignment:
                await session.RefreshRoots(scope, DistinctKeys(new object?[] { before, after }.OfType<object>().Select(Owner)));
                break;
            case DispatchNote:
                var shipmentIds = DistinctKeys(new[] { before, after }.OfType<DispatchNote>()
                    .Select(note => note.ShipmentId));
                await session.RefreshRoots(scope, await session.Keys("""
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1)
                    """, (object)shipmentIds));
                break;
            case Facility f:
                await session.RefreshFacility(scope, f.Id);
                break;
            case FacilityAlias:
                await session.RefreshAliases(scope, before as FacilityAlias, after as FacilityAlias);
                break;
            case EquipmentType t:
                await session.RefreshOwners(scope, t.Id, """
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
                await session.RefreshOwners(scope, e.Id, """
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
                await session.RefreshCustomer(scope, c.Id);
                break;
            case AccountManager manager:
                await session.RefreshOwners(scope, manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Profile profile:
                await session.RefreshOwners(scope, profile.Id, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences prefs:
                await session.RefreshOwners(scope, prefs.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }

        Task Direct(string column, string id) => session.RefreshOwners(scope, id,
            $"select id from loads where {column}=$1 and id>$2 order by id limit $3");
    }

    static string Owner(object row) => row switch
    {
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        await using (var command = session.Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                    OptionalText(rows, 3), OptionalText(rows, 4)));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await session.ReadStops(owners);
        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await session.ReadRelated($"""select load_id,id,name from {table} where load_id=any($1) order by id collate "C" limit 101""",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await session.ReadRelated("""
            select id,load_id,name from shipments where load_id=any($1) order by id collate "C" limit 101
            """, owners, r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipmentsByLoad = shipments.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var shipmentOwners = shipments.ToDictionary(s => s.Id, s => s.LoadId, StringComparer.Ordinal);
        var events = await ReadItems("tracking_events");
        var notes = (await session.ReadRelated("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1)
            order by id collate "C" limit 101
            """, shipmentOwners.Keys.ToArray(),
            r => (Owner: shipmentOwners[r.GetString(0)], Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(note => note.Owner, note => note.Value);
        var carriers = (await session.ReadRelated("select id,name from carriers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var customers = (await session.ReadRelated(
            "select id,name,external_reference,manager_id from customers where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), OptionalText(r, 2), OptionalText(r, 3))))
            .ToDictionary(c => c.Id);
        var managers = (await session.ReadRelated("select id,name from account_managers where id=any($1) limit 101",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1))))
            .ToDictionary(m => m.Id);
        var assignments = await session.ReadRelated("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var assignmentsByLoad = assignments.ToLookup(a => a.LoadId);
        var equipment = (await session.ReadRelated("select id,type_id from equipment where id=any($1) limit 101",
            DistinctKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id);
        var types = (await session.ReadRelated("select id,name from equipment_types where id=any($1) limit 101",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1))))
            .ToDictionary(t => t.Id);
        string? TypeName(string? equipmentId) =>
            Lookup(types, Lookup(equipment, equipmentId)?.TypeId)?.Name;
        var facilities = await session.ReadFacilities(stops);
        var preferences = await session.Names("preferences", customers.Keys);
        var profiles = await session.Names("profiles", carriers.Keys);
        var visits = await session.BuildVisits(
            loads.Select(load => (load.Id, Lookup(customers, load.CustomerId)?.Id)), stops, facilities);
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
        await session.WriteDocuments(scope, ids, loads.Count, documents);
    }
}

public sealed class RouteSearch
{
    readonly SearchSession session;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        session = new SearchSession(sql, db, name, size, Replace);
    }

    public Task InitializeAsync() => session.InitializeAsync();
    public Task BackfillAsync() => session.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => session.GetAsync<RouteDocument>(id);

    public Task ApplyAsync<T>(T? before, T? after) where T : class => (after ?? before) switch
    {
        Load load => session.ApplyAsync(scope => Replace(scope, [load.Id])),
        Stop => session.ApplyAsync(scope => session.RefreshStops(scope, before as Stop, after as Stop)),
        Customer customer => session.ApplyAsync(scope => session.RefreshCustomer(scope, customer.Id)),
        Facility facility => session.ApplyAsync(scope => session.RefreshFacility(scope, facility.Id)),
        FacilityAlias => session.ApplyAsync(scope => session.RefreshAliases(
            scope, before as FacilityAlias, after as FacilityAlias)),
        _ => Task.CompletedTask
    };

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId)>();
        await using (var command = session.Command(
            "select id,reference,customer_id from loads where id=any($1)", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), OptionalText(rows, 2)));

        var stops = await session.ReadStops(loads.Select(load => load.Id).ToArray());
        var customers = (await session.ReadRelated(
            "select id,name from customers where id=any($1) limit 101",
            DistinctKeys(loads.Select(load => load.CustomerId)),
            row => new Customer(row.GetString(0), row.GetString(1))))
            .ToDictionary(customer => customer.Id);
        var facilities = await session.ReadFacilities(stops);
        var visits = await session.BuildVisits(
            loads.Select(load => (load.Id, Lookup(customers, load.CustomerId)?.Id)), stops, facilities);
        var documents = loads.Select(load => new RouteDocument(load.Id, load.Reference,
            Lookup(customers, load.CustomerId)?.Name, visits[load.Id]));
        await session.WriteDocuments(scope, ids, loads.Count, documents);
    }
}

internal sealed class SearchSession(NpgsqlConnection sql, IMongoDatabase db, string name,
    int size, Func<Guid, string[], Task> replace)
{
    public NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    public async Task InitializeAsync()
    {
        await using var transaction = await sql.BeginTransactionAsync();
        // Serialize creation of the shared tables across independently initialized outputs.
        await Execute("select pg_advisory_xact_lock(7190747341342652930)");
        await Execute("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text, body jsonb not null,
                primary key(scope,root));
            """);
        await transaction.CommitAsync();
    }

    public async Task<T?> GetAsync<T>(string id) where T : class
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

    public async Task ApplyAsync(Func<Guid, Task> refresh)
    {
        await using var change = await sql.BeginTransactionAsync();
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        if (await command.ExecuteScalarAsync() is not Guid scope)
            throw new InvalidOperationException("No published view.");
        await refresh(scope);
        await change.CommitAsync();
    }

    async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
    }

    public async Task<string[]> Keys(string query, params object[] args)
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

    public async Task RefreshRoots(Guid scope, string[] ids)
    {
        foreach (var batch in ids.Chunk(size))
            await replace(scope, batch);
    }

    public Task RefreshStops(Guid scope, Stop? before, Stop? after) =>
        RefreshRoots(scope, DistinctKeys(new[] { before, after }.OfType<Stop>()
            .Where(stop => !stop.Cancelled).Select(stop => stop.LoadId)));

    public Task RefreshCustomer(Guid scope, string id) => RefreshOwners(scope, id, """
        select id from loads where customer_id=$1 and id>$2 order by id limit $3
        """);

    public Task RefreshFacility(Guid scope, string id) => RefreshOwners(scope, id, """
        select distinct l.id from stops s join loads l on l.id=s.load_id
        where s.facility_id=$1 and not s.cancelled and l.id>$2 order by l.id limit $3
        """);

    public async Task RefreshAliases(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => new AliasPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var existingPairs = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (existingPairs.Length > 0)
            await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), $"""
                select distinct l.id from {AliasPairsSql}
                join customers c on c.id=p."CustomerId"
                join loads l on l.customer_id=c.id
                join stops s on s.load_id=l.id and s.facility_id=p."FacilityId" and not s.cancelled
                where l.id>$2 order by l.id limit $3
                """);
    }

    public async Task RefreshOwners(Guid scope, string key, string query)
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

    public async Task<List<T>> ReadRelated<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read) =>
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

    public async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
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

    public static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    public static string? OptionalText(NpgsqlDataReader row, int column) =>
        row.IsDBNull(column) ? null : row.GetString(column);

    public static T? Lookup<T>(Dictionary<string, T> rows, string? key) where T : class =>
        key is null ? null : rows.GetValueOrDefault(key);

    public Task<List<Stop>> ReadStops(string[] owners) => ReadRelated("""
        select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
        order by sequence,id collate "C" limit 101
        """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));

    public Task<Dictionary<string, string>> ReadFacilities(IEnumerable<Stop> stops) =>
        Names("facilities", stops.Select(stop => stop.FacilityId));

    public async Task<Dictionary<string, Visit[]>> BuildVisits(
        IEnumerable<(string Id, string? MatchedCustomerId)> loads, List<Stop> stops,
        Dictionary<string, string> facilities)
    {
        var stopsByLoad = stops.ToLookup(stop => stop.LoadId);
        var owners = loads.ToArray();
        var aliases = await AliasNames(
            from load in owners
            where load.MatchedCustomerId is not null
            from stop in stopsByLoad[load.Id]
            where facilities.ContainsKey(stop.FacilityId)
            select new AliasPair(load.MatchedCustomerId!, stop.FacilityId));

        return owners.ToDictionary(load => load.Id, load => stopsByLoad[load.Id].Select(stop =>
        {
            var facilityName = Lookup(facilities, stop.FacilityId);
            if (facilityName is not null && load.MatchedCustomerId is not null &&
                aliases.TryGetValue(new AliasPair(load.MatchedCustomerId, stop.FacilityId), out var alias))
                facilityName = alias;
            return new Visit(stop.Id, stop.Sequence, facilityName);
        }).ToArray());
    }

    public async Task WriteDocuments<T>(Guid scope, string[] ids, int count, IEnumerable<T> documents)
    {
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (count > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents));
    }
}
