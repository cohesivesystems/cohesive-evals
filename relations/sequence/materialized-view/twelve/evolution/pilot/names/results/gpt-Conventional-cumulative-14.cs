using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly SearchView view;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        view = new SearchView(sql, db, name, size, routesOnly: false);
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
        view = new SearchView(sql, db, name, size, routesOnly: true);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync<RouteDocument>(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

internal sealed class SearchView
{
    readonly record struct AliasPair(string CustomerId, string FacilityId);

    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;

    readonly bool routesOnly;

    public SearchView(NpgsqlConnection sql, IMongoDatabase db, string name, int size, bool routesOnly)
    {
        this.routesOnly = routesOnly;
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
            id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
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
        return body switch
        {
            string json => JsonSerializer.Deserialize<T>(json),
            DBNull => null,
            _ => throw new InvalidOperationException("No published view.")
        };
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
            await using var save = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await save.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var retire = Command("delete from builds where name=$1 and last_root is null", name);
        await retire.ExecuteNonQueryAsync();
        await using var activate = Command("update builds set last_root=null where id=$1", scope);
        await activate.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var eventImage = after ?? before;
        if (routesOnly && eventImage is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (eventImage)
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
                var shipmentIds = DistinctKeys([(before as DispatchNote)?.ShipmentId,
                    (after as DispatchNote)?.ShipmentId]);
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
                    select l.id from equipment e
                    join equipment_assignments a on a.equipment_id=e.id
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
        Stop s => s.Cancelled ? null : s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        EquipmentAssignment a => a.LoadId,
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

        await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) pair("CustomerId" text, "FacilityId" text)
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            join stops s on s.load_id=l.id and s.facility_id=pair."FacilityId"
            where l.id>$2 and not s.cancelled order by l.id limit $3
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
        keys.Length == 0 ? Task.FromResult(new List<T>()) : ReadBounded(query, (object)keys, read);

    async Task<List<T>> ReadBounded<T>(string query, object parameter, Func<NpgsqlDataReader, T> read)
    {
        List<T> items = [];
        await using var command = Command(query, parameter);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<string, T>> Lookup<T>(string query, IEnumerable<string?> keys,
        Func<NpgsqlDataReader, T> read) =>
        (await ReadBounded(query, DistinctKeys(keys), r => (Id: r.GetString(0), Value: read(r))))
        .ToDictionary(row => row.Id, row => row.Value, StringComparer.Ordinal);

    static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    static string? OptionalText(NpgsqlDataReader row, int column) =>
        row.IsDBNull(column) ? null : row.GetString(column);

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection)
            .Find(Builders<Item>.Filter.In(i => i.Id, ids)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name, StringComparer.Ordinal);
    }

    async Task<Dictionary<AliasPair, string>> ReadAliases(AliasPair[] pairs)
    {
        if (pairs.Length == 0)
            return [];

        var aliases = await ReadBounded("""
            select a.customer_id,a.facility_id,a.name
            from facility_aliases a
            join jsonb_to_recordset($1::jsonb) pair("CustomerId" text, "FacilityId" text)
                on a.customer_id=pair."CustomerId" and a.facility_id=pair."FacilityId"
            limit 101
            """, JsonSerializer.Serialize(pairs),
            r => (Pair: new AliasPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)));
        return aliases.ToDictionary(alias => alias.Pair, alias => alias.Name);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        List<Load> loads = [];
        var loadQuery = routesOnly
            ? "select id,reference,customer_id from loads where id=any($1)"
            : "select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)";
        await using (var command = Command(loadQuery, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(routesOnly
                    ? new Load(rows.GetString(0), rows.GetString(1), null, OptionalText(rows, 2), null)
                    : new Load(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                        OptionalText(rows, 3), OptionalText(rows, 4)));

        var customers = routesOnly
            ? await Lookup("select id,name from customers where id=any($1) limit 101",
                loads.Select(l => l.CustomerId), r => new Customer(r.GetString(0), r.GetString(1)))
            : await Lookup("""
                select id,name,external_reference,manager_id from customers where id=any($1) limit 101
                """, loads.Select(l => l.CustomerId),
                r => new Customer(r.GetString(0), r.GetString(1), OptionalText(r, 2), OptionalText(r, 3)));

        var owners = loads.Select(l => l.Id).ToArray();
        var visits = await ReadVisits(loads, owners, customers);
        if (routesOnly)
        {
            await WriteDocuments(scope, ids, loads.Select(l =>
                new RouteDocument(l.Id, l.Reference, Find(customers, l.CustomerId)?.Name, visits[l.Id])));
            return;
        }

        var carriers = await Lookup("select id,name from carriers where id=any($1) limit 101",
            loads.Select(l => l.CarrierId), r => r.GetString(1));
        var assignments = await ReadBounded("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var equipment = await Lookup("select id,type_id from equipment where id=any($1) limit 101",
            loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId)),
            r => r.GetString(1));
        var equipmentTypes = await Lookup("select id,name from equipment_types where id=any($1) limit 101",
            equipment.Values, r => r.GetString(1));
        var managers = await Lookup("select id,name from account_managers where id=any($1) limit 101",
            customers.Values.Select(c => c.ManagerId), r => r.GetString(1));

        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await ReadBounded($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\" limit 101",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var notes = (await ReadBounded("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1)
            limit 101
            """, shipments.SelectMany(group => group).Select(shipment => shipment.Id).ToArray(),
            r => (ShipmentId: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(note => note.ShipmentId, note => note.Value, StringComparer.Ordinal);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var assignmentsByLoad = assignments.ToLookup(a => a.LoadId, StringComparer.Ordinal);
        var documents = loads.Select(l =>
        {
            var customer = Find(customers, l.CustomerId);
            var additionalEquipment = assignmentsByLoad[l.Id]
                .Select(a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId))).ToArray();
            var loadNotes = shipments[l.Id].SelectMany(shipment => notes[shipment.Id])
                .OrderBy(note => note.Id, StringComparer.Ordinal).ToArray();
            return new Document(l.Id, l.Reference, Find(carriers, l.CarrierId), customer?.Name,
                TypeName(l.EquipmentId), Find(preferences, l.CustomerId), Find(profiles, l.CarrierId),
                visits[l.Id], shipments[l.Id].ToArray(), events[l.Id].ToArray(), loadNotes,
                customer?.ExternalReference, Find(managers, customer?.ManagerId), additionalEquipment);
        });
        await WriteDocuments(scope, ids, documents);

        string? TypeName(string? equipmentId) => Find(equipmentTypes, Find(equipment, equipmentId));
    }

    async Task<Dictionary<string, Visit[]>> ReadVisits(List<Load> loads, string[] owners,
        Dictionary<string, Customer> customers)
    {
        var stops = await ReadBounded("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var stopsByLoad = stops.ToLookup(s => s.LoadId, StringComparer.Ordinal);
        var aliasPairs = (from load in loads
                          join customer in customers.Values on load.CustomerId equals customer.Id
                          from stop in stopsByLoad[load.Id]
                          where facilities.ContainsKey(stop.FacilityId)
                          select new AliasPair(customer.Id, stop.FacilityId)).Distinct().ToArray();
        var aliases = await ReadAliases(aliasPairs);
        return loads.ToDictionary(load => load.Id, load =>
        {
            var customer = Find(customers, load.CustomerId);
            return stopsByLoad[load.Id].Select(stop => new Visit(stop.Id, stop.Sequence,
                VisitName(customer, stop.FacilityId))).ToArray();
        }, StringComparer.Ordinal);

        string? VisitName(Customer? customer, string facilityId)
        {
            if (!facilities.TryGetValue(facilityId, out var facilityName))
                return null;
            return customer is not null && aliases.TryGetValue(new AliasPair(customer.Id, facilityId), out var alias)
                ? alias : facilityName;
        }
    }

    async Task WriteDocuments<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await using var remove = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await remove.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents (scope, root, body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
    }

    static T? Find<T>(Dictionary<string, T> values, string? key) where T : class =>
        key is null ? null : values.GetValueOrDefault(key);
}
