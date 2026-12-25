using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override async Task RefreshChange(object? before, object? after, Func<string[], Task> refresh)
    {
        if (await RefreshSharedChange(before, after, refresh))
            return;

        var change = after ?? before;
        switch (change)
        {
            case Shipment or TrackingEvent or EquipmentAssignment:
                await RefreshRoots(new[] { before, after }.OfType<object>().Select(row => row switch
                {
                    Shipment shipment => shipment.LoadId,
                    TrackingEvent tracking => tracking.LoadId,
                    EquipmentAssignment assignment => assignment.LoadId,
                    _ => throw new ArgumentException("Expected a child record.")
                }), refresh);
                break;
            case DispatchNote:
                await RefreshOwners("""
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """, new[] { before, after }.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray(),
                    refresh);
                break;
            case AccountManager manager:
                await RefreshOwners("""
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """, manager.Id, refresh);
                break;
            case Carrier carrier:
                await RefreshOwners("select id from loads where carrier_id=$1 and id>$2 order by id limit $3",
                    carrier.Id, refresh);
                break;
            case Profile profile:
                await RefreshOwners("""
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, profile.Id, refresh);
                break;
            case Preferences preferences:
                await RefreshOwners("""
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, preferences.Id, refresh);
                break;
            case Equipment or EquipmentType:
                var unitQuery = change is EquipmentType
                    ? "select id from equipment where type_id=$1"
                    : "select $1::text";
                await RefreshOwners($"""
                    with units(id) as ({unitQuery})
                    select id from loads where equipment_id in (select id from units) and id>$2
                    union
                    select l.id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units) and l.id>$2
                    order by id limit $3
                    """, change is Equipment equipment ? equipment.Id : ((EquipmentType)change).Id,
                    refresh);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
    }

    private sealed record Root(string Id, string Reference, string? CarrierId, string? CustomerId, string? EquipmentId);
    private sealed record Child(string Owner, Item Item);

    protected override async Task<IReadOnlyList<Document>> ReadDocuments(string[] ids)
    {
        var roots = await Query("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, r => new Root(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string, r[4] as string),
            (object)ids);
        var owners = roots.Select(l => l.Id).ToArray();
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string))).ToDictionary(c => c.Id);
        var managers = (await Read("select id,name from account_managers where id=any($1)",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id);
        var visits = await ReadVisits(owners, roots.Where(l => Find(customers, l.CustomerId) != null)
            .ToDictionary(l => l.Id, l => l.CustomerId!));
        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) order by id collate "C"
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var equipment = (await Read("select id,type_id from equipment where id=any($1)",
            DistinctKeys(roots.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id);
        string? TypeName(string? key) => Find(types, Find(equipment, key)?.TypeId)?.Name;
        var additional = assignments.ToLookup(a => a.LoadId,
            a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)));

        var shipments = await ReadChildren("shipments", "load_id", owners);
        var shipmentOwners = shipments.ToDictionary(s => s.Item.Id, s => s.Owner);
        var notes = (await ReadChildren("dispatch_notes", "shipment_id", shipmentOwners.Keys.ToArray()))
            .ToLookup(n => shipmentOwners[n.Owner], n => n.Item);
        var events = (await ReadChildren("tracking_events", "load_id", owners)).ToLookup(e => e.Owner, e => e.Item);
        var shipmentItems = shipments.ToLookup(s => s.Owner, s => s.Item);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        return roots.Select(l =>
        {
            var carrier = Find(carriers, l.CarrierId);
            var customer = Find(customers, l.CustomerId);
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                Find(preferences, customer?.Id), Find(profiles, carrier?.Id), visits[l.Id].ToArray(),
                shipmentItems[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                customer?.ExternalReference, Find(managers, customer?.ManagerId)?.Name, additional[l.Id].ToArray());
        }).ToArray();
    }

    private Task<List<Child>> ReadChildren(string table, string ownerColumn, string[] owners) =>
        Read($"select {ownerColumn},id,name from {table} where {ownerColumn}=any($1) order by id collate \"C\"",
            owners, r => new Child(r.GetString(0), new Item(r.GetString(1), r.GetString(2))));
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    public override Task ApplyAsync<T>(T? before, T? after) where T : class =>
        (after ?? before) is Load or Customer or Stop or Facility or FacilityAlias
            ? base.ApplyAsync(before, after)
            : Task.CompletedTask;

    protected override async Task RefreshChange(object? before, object? after, Func<string[], Task> refresh)
    {
        await RefreshSharedChange(before, after, refresh);
    }

    protected override async Task<IReadOnlyList<RouteDocument>> ReadDocuments(string[] ids)
    {
        var roots = await Query("select id,reference,customer_id from loads where id=any($1)",
            r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string), (object)ids);
        var customers = (await Read("select id,name from customers where id=any($1)",
            DistinctKeys(roots.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var visits = await ReadVisits(roots.Select(l => l.Id).ToArray(),
            roots.Where(l => Find(customers, l.CustomerId) != null).ToDictionary(l => l.Id, l => l.CustomerId!));
        return roots.Select(l => new RouteDocument(l.Id, l.Reference, Find(customers, l.CustomerId)?.Name,
            visits[l.Id].ToArray())).ToArray();
    }
}

public abstract class Store<TResult>(NpgsqlConnection sql, IMongoDatabase db, string name, int size)
    where TResult : class
{
    public async Task InitializeAsync()
    {
        await Execute("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
                primary key(scope,root));
            """);
    }

    public async Task<TResult?> GetAsync(string id)
    {
        var published = await Query("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, r => r[0] as string, name, id);
        if (published.Count == 0)
            throw new InvalidOperationException("No published view.");
        return published[0] is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
    }

    public async Task BackfillAsync()
    {
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
        var builds = await Query("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, r => (Id: r.GetGuid(0), Cursor: r.GetString(1)), name);
        var (scope, cursor) = builds.Single();
        while (true)
        {
            var ids = await Query("select id from loads where id>$1 order by id limit $2",
                r => r.GetString(0), cursor, size);
            if (ids.Count == 0)
                break;
            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids.ToArray());
            cursor = ids[^1];
            await Execute("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from builds where name=$1 and last_root is null", name);
        await Execute("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    public virtual async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var published = await Query("select id from builds where name=$1 and last_root is null",
            r => r.GetGuid(0), name);
        if (published.Count == 0)
            throw new InvalidOperationException("No published view.");
        await RefreshChange(before, after, ids => Replace(published[0], ids));
        await change.CommitAsync();
    }

    protected abstract Task RefreshChange(object? before, object? after, Func<string[], Task> refresh);

    protected abstract Task<IReadOnlyList<TResult>> ReadDocuments(string[] ids);

    private async Task Replace(Guid scope, string[] ids)
    {
        var documents = await ReadDocuments(ids);
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await Execute("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
    }

    protected async Task<bool> RefreshSharedChange(object? before, object? after, Func<string[], Task> refresh)
    {
        switch (after ?? before)
        {
            case Load load:
                await refresh([load.Id]);
                break;
            case Customer customer:
                await RefreshOwners("select id from loads where customer_id=$1 and id>$2 order by id limit $3",
                    customer.Id, refresh);
                break;
            case Stop:
                await RefreshRoots(new[] { before, after }.OfType<Stop>().Where(s => !s.Cancelled)
                    .Select(s => s.LoadId), refresh);
                break;
            case Facility facility:
                await RefreshOwners("""
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 and not s.cancelled order by l.id limit $3
                    """, facility.Id, refresh);
                break;
            case FacilityAlias:
                var aliases = new[] { before, after }.OfType<FacilityAlias>().ToArray();
                var facilities = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => facilities.ContainsKey(a.FacilityId))
                    .Select(a => new { customer_id = a.CustomerId, facility_id = a.FacilityId }).Distinct().ToArray();
                if (pairs.Length != 0)
                    await RefreshOwners("""
                        select distinct l.id from jsonb_to_recordset($1::jsonb) p(customer_id text, facility_id text)
                        join stops s on s.facility_id=p.facility_id
                        join loads l on l.id=s.load_id and l.customer_id=p.customer_id
                        join customers c on c.id=l.customer_id
                        where l.id>$2 and not s.cancelled order by l.id limit $3
                        """, JsonSerializer.Serialize(pairs), refresh);
                break;
            default:
                return false;
        }
        return true;
    }

    protected async Task RefreshRoots(IEnumerable<string> owners, Func<string[], Task> refresh)
    {
        foreach (var batch in owners.Distinct().Order(StringComparer.Ordinal).Chunk(size))
            await refresh(batch);
    }

    protected async Task RefreshOwners(string query, object key, Func<string[], Task> refresh)
    {
        var cursor = "";
        while (true)
        {
            var ids = await Query(query, r => r.GetString(0), key, cursor, size);
            if (ids.Count == 0)
                return;
            await refresh(ids.ToArray());
            cursor = ids[^1];
        }
    }

    protected async Task<ILookup<string, Visit>> ReadVisits(string[] owners, Dictionary<string, string> customerByLoad)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled order by sequence,id
            """, owners, r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2),
                Facility: r.GetString(3)));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => customerByLoad.ContainsKey(s.Owner) && names.ContainsKey(s.Facility))
            .Select(s => (Customer: customerByLoad[s.Owner], s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.ToLookup(s => s.Owner, s => new Visit(s.Id, s.Sequence,
            customerByLoad.TryGetValue(s.Owner, out var customer) &&
            aliases.TryGetValue((customer, s.Facility), out var alias) ? alias : names.GetValueOrDefault(s.Facility)));
    }

    protected static string[] DistinctKeys(IEnumerable<string?> keys) => keys.OfType<string>().Distinct().ToArray();

    protected static T? Find<T>(Dictionary<string, T> values, string? key) where T : class =>
        key == null ? null : values.GetValueOrDefault(key);

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    protected async Task<List<T>> Read<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map,
        params object[] extra)
    {
        if (keys.Length == 0)
            return [];
        var rows = await Query(query + " limit 101", map, [keys, .. extra]);
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows;
    }

    protected async Task<List<T>> Query<T>(string query, Func<NpgsqlDataReader, T> map, params object[] arguments)
    {
        await using var command = Command(query, arguments);
        await using var reader = await command.ExecuteReaderAsync();
        List<T> rows = [];
        while (await reader.ReadAsync())
            rows.Add(map(reader));
        return rows;
    }

    private async Task Execute(string query, params object[] arguments)
    {
        await using var command = Command(query, arguments);
        await command.ExecuteNonQueryAsync();
    }

    private NpgsqlCommand Command(string query, object[] arguments)
    {
        var command = new NpgsqlCommand(query, sql);
        foreach (var argument in arguments)
            command.Parameters.AddWithValue(argument);
        return command;
    }
}
