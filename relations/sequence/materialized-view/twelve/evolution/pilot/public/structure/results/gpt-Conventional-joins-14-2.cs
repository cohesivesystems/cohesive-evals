using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size, operators) { }

    protected override async Task Apply<T>(Guid scope, T? before, T? after) where T : class
    {
        if (await RefreshDerived(before, after, ids => Replace(scope, ids)))
            return;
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
                await RefreshCustomers(scope, c.Id);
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
        var loads = await RootRows("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, ids, r => new Load(r.GetString(0), r.GetString(1), r[2] as string,
                r[3] as string, r[4] as string));
        var owners = loads.Select(l => l.Id).ToArray();
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, LookupKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            LookupKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var managerNames = (await Read("select id,name from account_managers where id=any($1)",
            LookupKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        Customer? CustomerFor(Load load) =>
            load.CustomerId is { } id ? customers.GetValueOrDefault(id) : null;
        Carrier? CarrierFor(Load load) =>
            load.CarrierId is { } id ? carriers.GetValueOrDefault(id) : null;

        var units = await Units(loads, owners);
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName));
        var visits = await Visits(loads.ToDictionary(l => l.Id, l => CustomerFor(l)?.Id));
        var shipmentRows = await Read("""
            select id,load_id,name from shipments where load_id=any($1) order by id
            """, owners, r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Id, s => s.LoadId);
        var shipments = shipmentRows.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var events = (await Read("""
            select load_id,id,name from tracking_events where load_id=any($1) order by id
            """, owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(e => e.Owner, e => e.Value);
        var notes = (await Read("""
            select id,shipment_id,name from dispatch_notes where shipment_id=any($1) order by id
            """, shipmentOwners.Keys.ToArray(), r => new DispatchNote(r.GetString(0), r.GetString(1), r.GetString(2))))
            .ToLookup(n => shipmentOwners[n.ShipmentId], n => new Item(n.Id, n.Name));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        await Save(scope, ids, loads.Select(l =>
        {
            var customer = CustomerFor(l);
            var carrier = CarrierFor(l);
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name,
                primary.GetValueOrDefault(l.Id),
                customer == null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier == null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(),
                notes[l.Id].ToArray(), customer?.ExternalReference,
                customer?.ManagerId is { } managerId ? managerNames.GetValueOrDefault(managerId) : null,
                extra[l.Id].ToArray());
        }));
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size, operators) { }

    protected override bool Handles(object? change) =>
        change is Load or Customer or Stop or Facility or FacilityAlias;

    protected override async Task Apply<T>(Guid scope, T? before, T? after) where T : class
    {
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer customer:
                await RefreshCustomers(scope, customer.Id);
                break;
            default:
                await RefreshDerived(before, after, ids => Replace(scope, ids));
                break;
        }
    }

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = await RootRows("select id,reference,customer_id from loads where id=any($1)", ids,
            r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string));
        var customers = (await Read("select id,name from customers where id=any($1)",
            LookupKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        Customer? CustomerFor(string? id) => id == null ? null : customers.GetValueOrDefault(id);
        var visits = await Visits(loads.ToDictionary(l => l.Id, l => CustomerFor(l.CustomerId)?.Id));

        await Save(scope, ids, loads.Select(l => new RouteDocument(l.Id, l.Reference,
            CustomerFor(l.CustomerId)?.Name, visits[l.Id].ToArray())));
    }
}

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name,
    int pageSize, NpgsqlDataSource operators) : Inputs(connection, database, pageSize) where TResult : class
{
    public async Task InitializeAsync()
    {
        await using var schema = await operators.OpenConnectionAsync();
        await using var transaction = await schema.BeginTransactionAsync();
        // Both views initialize the same tables. Serialize their DDL.
        await using var schemaLock = new NpgsqlCommand(
            "select pg_advisory_xact_lock(hashtext('public.builds'), hashtext('public.documents'))", schema, transaction);
        await schemaLock.ExecuteNonQueryAsync();
        await using var command = new NpgsqlCommand("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
                primary key(scope,root));
            """, schema, transaction);
        await command.ExecuteNonQueryAsync();
        await transaction.CommitAsync();
    }

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync()) throw new InvalidOperationException("No published view.");
        return row[0] is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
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
        await retire.ExecuteNonQueryAsync();
        await using var promote = Command("update builds set last_root=null where id=$1", scope);
        await promote.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (!Handles(after ?? before)) return;
        await using var change = await sql.BeginTransactionAsync();
        await Apply(await Published(), before, after);
        await change.CommitAsync();
    }

    protected virtual bool Handles(object? change) => true;
    protected abstract Task Apply<T>(Guid scope, T? before, T? after) where T : class;
    protected abstract Task Replace(Guid scope, string[] ids);

    protected Task RefreshCustomers(Guid scope, string id) => RefreshOwners(scope, id,
        "select id from loads where customer_id=$1 and id>$2 order by id limit $3");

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
        await using var remove = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await remove.ExecuteNonQueryAsync();
        await using var insert = Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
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

    protected static string[] LookupKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct().ToArray();

    protected Task<T[]> RootRows<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map) =>
        ReadRows(query, keys, map, false);

    protected Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map, params object[] extra) =>
        ReadRows(query + " limit 101", keys, map, true, extra);

    async Task<T[]> ReadRows<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map, bool bounded, params object[] extra)
    {
        if (keys.Count == 0) return [];
        await using var command = Command(query, [keys.ToArray(), .. extra]);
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
        var ids = LookupKeys(keys);
        if (ids.Length == 0) return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection)
            .Find(filter, new FindOptions { Collation = Collation.Simple }).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    const string Visible = " and not s.cancelled";
    protected async Task<ILookup<string, Visit>> Visits(IReadOnlyDictionary<string, string?> customers)
    {
        var stops = await Read("""
            select s.id,s.load_id,s.sequence,s.facility_id
            from stops s where s.load_id=any($1)
            """ + Visible + " order by s.sequence,s.id", customers.Keys.ToArray(),
            r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2),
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

    // Resolve changes whose effective keys depend on filtering, a composite
    // relationship or a union of paths. The caller owns the whole transaction.
    protected async Task<bool> RefreshDerived<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
    {
        object?[] images = [before, after];
        string query;
        object key;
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
                key = f.Id;
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct s.load_id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join jsonb_to_recordset($1::jsonb) p(c text,f text) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + Visible;
                key = JsonSerializer.Serialize(pairs.Select(a => new { c = a.CustomerId, f = a.FacilityId }).Distinct());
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
                key = change is Equipment e ? e.Id : ((EquipmentType)change).Id;
                break;
            case DispatchNote:
                query = "select distinct l.id as root from shipments s join loads l on l.id=s.load_id where s.id=any($1)";
                key = images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray();
                break;
            default:
                return false;
        }
        var cursor = "";
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>$2 order by root limit $3",
                key, cursor, size);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }
    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    protected sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    protected async Task<EquipmentPage> Units(IReadOnlyList<Load> loads, string[] owners)
    {
        var primary = loads.Where(l => l.EquipmentId != null).ToDictionary(l => l.Id, l => l.EquipmentId!);
        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) order by id
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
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
