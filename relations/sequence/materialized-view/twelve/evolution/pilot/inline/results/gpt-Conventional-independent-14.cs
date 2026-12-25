using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size, isRoute: false)
    {
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        if (await RefreshDerived(before, after, ids => Replace(scope, ids)))
        {
            await change.CommitAsync();
            return;
        }
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent:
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
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        await using var command = Command(
            "select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)", (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), rows[2] as string,
                    rows[3] as string, rows[4] as string));
        }

        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            DistinctKeys(loads.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var managers = (await Read("select id,name from account_managers where id=any($1)",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        var owners = loads.Select(l => l.Id).ToArray();
        var customerByRoot = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var visits = await Visits(owners, customerByRoot);
        var units = await Units(owners, loads.Where(l => l.EquipmentId != null)
            .ToDictionary(l => l.Id, l => l.EquipmentId!));
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName));

        var shipments = await Read("select id,load_id,name from shipments where load_id=any($1)", owners,
            r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipmentOwners = shipments.ToDictionary(s => s.Id, s => s.LoadId);
        var shipmentItems = shipments.OrderBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var events = (await Read("select id,load_id,name from tracking_events where load_id=any($1)", owners,
            r => new TrackingEvent(r.GetString(0), r.GetString(1), r.GetString(2))))
            .OrderBy(e => e.Id, StringComparer.Ordinal).ToLookup(e => e.LoadId, e => new Item(e.Id, e.Name));
        var notes = (await Read("select id,shipment_id,name from dispatch_notes where shipment_id=any($1)",
            shipmentOwners.Keys.ToArray(), r => new DispatchNote(r.GetString(0), r.GetString(1), r.GetString(2))))
            .OrderBy(n => n.Id, StringComparer.Ordinal)
            .ToLookup(n => shipmentOwners[n.ShipmentId], n => new Item(n.Id, n.Name));

        await Save(scope, ids, loads.Select(load =>
        {
            var customer = load.CustomerId == null ? null : customers.GetValueOrDefault(load.CustomerId);
            var carrier = load.CarrierId == null ? null : carriers.GetValueOrDefault(load.CarrierId);
            return new Document(load.Id, load.Reference, carrier?.Name, customer?.Name,
                primary.GetValueOrDefault(load.Id),
                customer == null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier == null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[load.Id].ToArray(), shipmentItems[load.Id].ToArray(), events[load.Id].ToArray(),
                notes[load.Id].ToArray(), customer?.ExternalReference,
                customer?.ManagerId is string manager ? managers.GetValueOrDefault(manager)?.Name : null,
                extra[load.Id].ToArray());
        }));
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size, isRoute: true)
    {
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var image = after ?? before;
        if (image is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        switch (image)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer customer:
                await RefreshOwners(scope, customer.Id,
                    "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
            default:
                await RefreshDerived(before, after, ids => Replace(scope, ids));
                break;
        }
        await change.CommitAsync();
    }

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId)>();
        await using var command = Command("select id,reference,customer_id from loads where id=any($1)", (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string));
        }

        var customers = (await Read("select id,name from customers where id=any($1)",
            DistinctKeys(loads.Select(l => l.CustomerId)),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(c => c.Id, c => c.Name);
        var customerByRoot = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var visits = await Visits(loads.Select(l => l.Id).ToArray(), customerByRoot);

        await Save(scope, ids, loads.Select(l => new RouteDocument(l.Id, l.Reference,
            l.CustomerId == null ? null : customers.GetValueOrDefault(l.CustomerId), visits[l.Id].ToArray())));
    }
}

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize, bool isRoute)
    : Inputs(connection, database, pageSize) where TResult : class
{
    public async Task InitializeAsync()
    {
        await using var transaction = await sql.BeginTransactionAsync();
        // Both outputs may initialize the same storage tables on separate connections.
        await using var schemaLock = Command("select pg_advisory_xact_lock(hashtext('public.builds'), hashtext('public.documents'))");
        await schemaLock.ExecuteNonQueryAsync();
        await using var schema = Command("""
            create table if not exists public.builds(
                id uuid primary key default gen_random_uuid(), name text not null, last_root text,
                is_route boolean not null default false);
            create unique index if not exists build_state on public.builds(name,is_route,(last_root is null));
            create table if not exists public.documents(
                scope uuid references public.builds on delete cascade, root text, body jsonb not null,
                primary key(scope,root));
            """);
        await schema.ExecuteNonQueryAsync();
        await transaction.CommitAsync();
    }

    protected async Task<Guid> Published()
    {
        await using var command = Command(
            "select id from builds where name=$1 and is_route=$2 and last_root is null", name, isRoute);
        return await command.ExecuteScalarAsync() is Guid id ? id : throw Unpublished();
    }

    static InvalidOperationException Unpublished() => new("No published view.");

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$3
            where b.name=$1 and b.is_route=$2 and b.last_root is null
            """, name, isRoute, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw Unpublished();
        return body is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
    }

    public async Task BackfillAsync()
    {
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
        await using var start = Command("""
            insert into builds(name,last_root,is_route) values($1,'',$2)
            on conflict(name,is_route,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name, isRoute);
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
            await using var advance = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await advance.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var remove = Command(
            "delete from builds where name=$1 and is_route=$2 and last_root is null", name, isRoute);
        await remove.ExecuteNonQueryAsync();
        await using var finish = Command("update builds set last_root=null where id=$1", scope);
        await finish.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    protected abstract Task Replace(Guid scope, string[] ids);

    protected async Task RefreshOwners(Guid scope, string key, string query)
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

    protected async Task Save(Guid scope, string[] ids, IEnumerable<TResult> documents)
    {
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
    }
}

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

    protected async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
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

    protected static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct().ToArray();

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(Builders<Item>.Filter.In(i => i.Id, ids)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    const string Visible = " and not s.cancelled";

    protected async Task<ILookup<string, Visit>> Visits(IReadOnlyList<string> ids,
        IReadOnlyDictionary<string, string> customerByRoot)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled
            """, ids, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var names = await Names("facilities", stops.Select(s => s.FacilityId));
        var pairs = stops.Where(s => customerByRoot.ContainsKey(s.LoadId) && names.ContainsKey(s.FacilityId))
            .Select(s => (Customer: customerByRoot[s.LoadId], Facility: s.FacilityId)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence,
                customerByRoot.TryGetValue(s.LoadId, out var customer) &&
                aliases.TryGetValue((customer, s.FacilityId), out var alias)
                    ? alias : names.GetValueOrDefault(s.FacilityId)));
    }

    // Resolve changes whose effective keys depend on filtering, a composite
    // relationship or a union of paths. The caller owns the whole transaction.
    protected async Task<bool> RefreshDerived<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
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
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$1" + Visible;
                args = [f.Id];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct l.id as root from stops s join loads l on l.id=s.load_id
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
                    union select l.id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units)
                    """;
                args = [change is Equipment e ? e.Id : ((EquipmentType)change).Id];
                break;
            case DispatchNote:
                query = "select distinct l.id as root from shipments s join loads l on l.id=s.load_id where s.id=any($1)";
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
    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    protected sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    protected async Task<EquipmentPage> Units(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string> primary)
    {
        var assignments = await Read("select id,load_id,equipment_id from equipment_assignments where load_id=any($1)",
            ids, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        return new(primary.Select(p => new PrimaryUnit(p.Key, Name(p.Value))).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, Name(a.EquipmentId))).ToArray());
    }
}
