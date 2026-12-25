using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class => ApplyChange(before, after);

    protected override Task RefreshChange(Guid scope, object? before, object? after)
    {
        switch (after ?? before)
        {
            case Shipment or TrackingEvent:
                return RefreshRoots(scope, new[] { before, after }.OfType<object>().Select(row => row switch
                {
                    Shipment shipment => shipment.LoadId,
                    TrackingEvent trackingEvent => trackingEvent.LoadId,
                    _ => throw new ArgumentException("Expected a child record.")
                }));
            case AccountManager manager:
                return RefreshOwners(scope, manager.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
            case Carrier carrier:
                return RefreshOwners(scope, carrier.Id,
                    "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
            case Profile profile:
                return RefreshOwners(scope, profile.Id, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
            case Preferences preferences:
                return RefreshOwners(scope, preferences.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
            case EquipmentAssignment:
                return RefreshRoots(scope, new[] { before, after }.OfType<EquipmentAssignment>()
                    .Select(assignment => assignment.LoadId));
            case Equipment equipment:
                return RefreshEquipmentOwners(scope, equipment.Id, "select $1::text");
            case EquipmentType type:
                return RefreshEquipmentOwners(scope, type.Id, "select id from equipment where type_id=$1");
            case DispatchNote:
                return RefreshOwners(scope, new[] { before, after }.OfType<DispatchNote>()
                    .Select(note => note.ShipmentId).Distinct().ToArray(), """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """);
            default:
                return base.RefreshChange(scope, before, after);
        }
    }

    Task RefreshEquipmentOwners(Guid scope, string key, string unitQuery) => RefreshOwners(scope, key, $"""
        select id from (
            with units(id) as ({unitQuery})
            select id from loads where equipment_id in (select id from units) and id>$2
            union
            select l.id from equipment_assignments a join loads l on l.id=a.load_id
            where a.equipment_id in (select id from units) and l.id>$2
        ) owners order by id limit $3
        """);

    protected override async Task<Document[]> Project(string[] ids)
    {
        var roots = await LoadRows("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, ids, r => new Load(r.GetString(0), r.GetString(1), r[2] as string,
                r[3] as string, r[4] as string));
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            roots.Select(l => l.CarrierId).OfType<string>().Distinct().ToArray(),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            roots.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string))).ToDictionary(c => c.Id);
        var loads = new List<(string Id, string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? External)>();
        Dictionary<string, string> managers = [];
        foreach (var root in roots)
        {
            var carrier = root.CarrierId == null ? null : carriers.GetValueOrDefault(root.CarrierId);
            var customer = root.CustomerId == null ? null : customers.GetValueOrDefault(root.CustomerId);
            loads.Add((root.Id, root.Reference, carrier?.Id, carrier?.Name,
                customer?.Id, customer?.Name, customer?.ExternalReference));
            if (customer?.ManagerId is string manager) managers[root.Id] = manager;
        }
        var owners = loads.Select(l => l.Id).ToArray();
        var managerNames = (await Read("""
            select id,name from account_managers where id=any($1)
            """, managers.Values.Distinct().ToArray(),
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var units = await Units(roots, owners);
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName));
        var visits = await Visits(owners, loads.ToDictionary(l => l.Id, l => l.CustomerId));
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipmentRows = await Read("""
            select id,load_id,name from shipments where load_id=any($1) order by id
            """, owners, r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipments = shipmentRows.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var events = await Items("tracking_events");
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Id, s => s.LoadId);
        var notes = (await Read("""
            select id,shipment_id,name from dispatch_notes where shipment_id=any($1) order by id
            """, shipmentOwners.Keys.ToArray(),
            r => (Owner: shipmentOwners[r.GetString(1)], Value: new Item(r.GetString(0), r.GetString(2)))))
            .ToLookup(n => n.Owner, n => n.Value);
        var preferences = await Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Select(l => l.CarrierId));
        return loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            primary.GetValueOrDefault(l.Id),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(), l.External
            , managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null
            , extra[l.Id].ToArray()
        )).ToArray();
    }

    sealed record PrimaryUnit(string Id, string? TypeName);
    sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    async Task<EquipmentPage> Units(IReadOnlyList<Load> loads, string[] owners)
    {
        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var keys = loads.Select(l => l.EquipmentId).OfType<string>()
            .Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        return new(loads.Select(l => new PrimaryUnit(l.Id, l.EquipmentId is string id ? Name(id) : null)).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, Name(a.EquipmentId))).ToArray());
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        (after ?? before) is Load or Customer or Stop or Facility or FacilityAlias
            ? ApplyChange(before, after) : Task.CompletedTask;

    protected override async Task<RouteDocument[]> Project(string[] ids)
    {
        var loads = await LoadRows("select id,reference,customer_id from loads where id=any($1)", ids,
            r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string));
        var customers = (await Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => new Customer(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var matchedCustomers = loads.ToDictionary(l => l.Id,
            l => l.CustomerId == null ? null : customers.GetValueOrDefault(l.CustomerId));
        var visits = await Visits(loads.Select(l => l.Id).ToArray(),
            matchedCustomers.ToDictionary(l => l.Key, l => l.Value?.Id));
        return loads.Select(l => new RouteDocument(l.Id, l.Reference, matchedCustomers[l.Id]?.Name,
            visits[l.Id].ToArray())).ToArray();
    }
}

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize)
    : Inputs(connection, database, pageSize) where TResult : class
{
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

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return row.IsDBNull(0) ? null : JsonSerializer.Deserialize<TResult>(row.GetString(0));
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
        await using var activate = Command("update builds set last_root=null where id=$1", scope);
        await retire.ExecuteNonQueryAsync();
        await activate.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    protected async Task ApplyChange(object? before, object? after)
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        await RefreshChange(scope, before, after);
        await change.CommitAsync();
    }

    protected virtual Task RefreshChange(Guid scope, object? before, object? after)
    {
        switch (after ?? before)
        {
            case Load load:
                return Replace(scope, [load.Id]);
            case Customer customer:
                return RefreshOwners(scope, customer.Id,
                    "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
            case Stop:
                return RefreshRoots(scope, new[] { before, after }.OfType<Stop>()
                    .Where(stop => !stop.Cancelled).Select(stop => stop.LoadId));
            case Facility facility:
                return RefreshOwners(scope, facility.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 and not s.cancelled
                    order by l.id limit $3
                    """);
            case FacilityAlias:
                return RefreshAliasOwners(scope, new[] { before, after }.OfType<FacilityAlias>());
            default:
                throw new ArgumentException("Unsupported change.");
        }
    }

    async Task RefreshAliasOwners(Guid scope, IEnumerable<FacilityAlias> aliases)
    {
        var pairs = aliases.Select(alias => (alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var existing = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (existing.Length == 0)
            return;

        // A composite key set preserves the original customer and facility pairings.
        await RefreshOwners(scope, existing.Select(pair => pair.CustomerId).ToArray(), """
            select distinct l.id from stops s join loads l on l.id=s.load_id
            join customers c on c.id=l.customer_id
            join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
            where l.id>$2 and not s.cancelled order by l.id limit $3
            """, (object)existing.Select(pair => pair.FacilityId).ToArray());
    }

    protected async Task RefreshRoots(Guid scope, IEnumerable<string> roots)
    {
        foreach (var batch in roots.Distinct().Order(StringComparer.Ordinal).Chunk(size))
            await Replace(scope, batch);
    }

    protected async Task RefreshOwners(Guid scope, object key, string query, params object[] extra)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, [key, cursor, size, .. extra]);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    protected abstract Task<TResult[]> Project(string[] ids);

    async Task Replace(Guid scope, string[] ids)
    {
        var documents = await Project(ids);
        await using var remove = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await using var insert = Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await remove.ExecuteNonQueryAsync();
        await insert.ExecuteNonQueryAsync();
    }
}

// Source limits apply before assembly, including when multiple paths need the same keys.
public abstract class Inputs(NpgsqlConnection connection, IMongoDatabase database, int pageSize)
{
    protected readonly NpgsqlConnection sql = connection;
    protected readonly IMongoDatabase db = database;
    protected readonly int size = pageSize;

    protected NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    protected async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    protected Task<T[]> LoadRows<T>(string query, string[] ids, Func<NpgsqlDataReader, T> map) =>
        ReadRows(query, [ids], map, false);

    protected Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map, params object[] extra) =>
        keys.Count == 0 ? Task.FromResult(Array.Empty<T>()) :
            ReadRows(query + " limit 101", [keys.ToArray(), .. extra], map, true);

    async Task<T[]> ReadRows<T>(string query, object[] args, Func<NpgsqlDataReader, T> map, bool bounded)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (bounded && result.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    protected async Task<ILookup<string, Visit>> Visits(string[] owners,
        IReadOnlyDictionary<string, string?> customers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled order by sequence,id
            """, owners, r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2),
                Facility: r.GetString(3), Customer: customers[r.GetString(1)]));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.ToLookup(s => s.Owner, s => new Visit(s.Id, s.Sequence,
            s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                ? alias : names.GetValueOrDefault(s.Facility)));
    }
}
