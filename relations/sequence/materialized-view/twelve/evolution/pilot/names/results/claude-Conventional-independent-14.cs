using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<Document>(sql, db, name, size), ISearch
{
    protected override async Task Dispatch<T>(Guid scope, T? before, T? after) where T : class
    {
        if (await RefreshDerived(before, after, ids => Replace(scope, ids))) return;
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent:
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).Distinct(StringComparer.Ordinal);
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
                await RefreshOwners(scope, c.Id, "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
                break;
            case Customer c:
                await RefreshOwners(scope, c.Id, "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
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
    }

    static string Owner(object row) => row switch
    {
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = await LoadRows(ids);
        var owners = loads.Select(l => l.Id).ToArray();
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            loads.Select(l => l.CarrierId).OfType<string>().Distinct(StringComparer.Ordinal).ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct(StringComparer.Ordinal).ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1), External: r[2] as string, Manager: r[3] as string)))
            .ToDictionary(x => x.Id);
        var managerNames = (await Read("select id,name from account_managers where id=any($1)",
            customers.Values.Select(c => c.Manager).OfType<string>().Distinct(StringComparer.Ordinal).ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var units = await Units(loads);
        var visits = await Visits(owners, loads.ToDictionary(l => l.Id,
            l => l.CustomerId != null && customers.ContainsKey(l.CustomerId) ? l.CustomerId : null));
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\"",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = (await Notes(owners)).ToLookup(n => n.LoadId, n => new Item(n.Id, n.Name));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        await Save(scope, ids, loads.Select(l =>
        {
            var hasCust = l.CustomerId != null && customers.ContainsKey(l.CustomerId);
            var cust = hasCust ? customers[l.CustomerId!] : default;
            var hasCarrier = l.CarrierId != null && carriers.ContainsKey(l.CarrierId);
            return new Document(l.Id, l.Reference,
                hasCarrier ? carriers[l.CarrierId!] : null,
                hasCust ? cust.Name : null,
                units.Primary.GetValueOrDefault(l.Id),
                hasCust ? preferences.GetValueOrDefault(cust.Id) : null,
                hasCarrier ? profiles.GetValueOrDefault(l.CarrierId!) : null,
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                hasCust ? cust.External : null,
                hasCust && cust.Manager != null ? managerNames.GetValueOrDefault(cust.Manager) : null,
                units.Extra[l.Id].ToArray());
        }));
    }
}

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<RouteDocument>(sql, db, name, size)
{
    protected override async Task Dispatch<T>(Guid scope, T? before, T? after) where T : class
    {
        switch (after ?? before)
        {
            case Stop or Facility or FacilityAlias:
                await RefreshDerived(before, after, ids => Replace(scope, ids));
                break;
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer c:
                await RefreshOwners(scope, c.Id, "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
        }
    }

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = await LoadRows(ids);
        var customers = (await Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct(StringComparer.Ordinal).ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        var visits = await Visits(loads.Select(l => l.Id).ToArray(), loads.ToDictionary(l => l.Id,
            l => l.CustomerId != null && customers.ContainsKey(l.CustomerId) ? l.CustomerId : null));
        await Save(scope, ids, loads.Select(l => new RouteDocument(l.Id, l.Reference,
            l.CustomerId != null ? customers.GetValueOrDefault(l.CustomerId) : null, visits[l.Id].ToArray())));
    }
}

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize)
    : Inputs(connection, database, pageSize) where TResult : class
{
    public Task InitializeAsync() => Command("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """).ExecuteNonQueryAsync();

    async Task<Guid> Published() =>
        await Command("select id from builds where name=$1 and last_root is null", name)
            .ExecuteScalarAsync() is Guid id ? id : throw new InvalidOperationException("No published view.");

    public async Task<TResult?> GetAsync(string id)
    {
        var body = await Command("select body from documents where scope=$1 and root=$2", await Published(), id)
            .ExecuteScalarAsync();
        return body is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
    }

    public async Task BackfillAsync()
    {
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
        Guid scope;
        string cursor;
        await using (var start = Command("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name))
        await using (var row = await start.ExecuteReaderAsync())
        {
            await row.ReadAsync();
            scope = row.GetGuid(0);
            cursor = row.IsDBNull(1) ? "" : row.GetString(1);
        }
        while (true)
        {
            var ids = await Keys("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
                break;
            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids);
            cursor = ids[^1];
            await Command("update builds set last_root=$2 where id=$1", scope, cursor).ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", name).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        await Dispatch(scope, before, after);
        await change.CommitAsync();
    }

    protected abstract Task Dispatch<T>(Guid scope, T? before, T? after) where T : class;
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

    protected async Task Save<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents.ToArray())).ExecuteNonQueryAsync();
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

    protected sealed record LoadRow(string Id, string Reference, string? CarrierId, string? CustomerId, string? EquipmentId);

    // Bounded by the page size, not by the source row limit.
    protected async Task<LoadRow[]> LoadRows(string[] ids)
    {
        if (ids.Length == 0) return [];
        await using var command = Command("select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)",
            (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        List<LoadRow> result = [];
        while (await rows.ReadAsync())
            result.Add(new(rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string, rows[4] as string));
        return result.OrderBy(l => l.Id, StringComparer.Ordinal).ToArray();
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

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    protected sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

    // customers maps each existing load to its existing customer ID (or null).
    protected async Task<ILookup<string, Visit>> Visits(string[] ids, Dictionary<string, string?> customers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled order by sequence,id collate "C"
            """, ids, r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2), Facility: r.GetString(3)));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => customers.GetValueOrDefault(s.Owner) != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer: customers[s.Owner]!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.Select(s =>
        {
            var customer = customers.GetValueOrDefault(s.Owner);
            string? shown = names.GetValueOrDefault(s.Facility);
            if (shown != null && customer != null && aliases.TryGetValue((customer, s.Facility), out var alias))
                shown = alias;
            return (s.Owner, Visit: new Visit(s.Id, s.Sequence, shown));
        }).ToLookup(x => x.Owner, x => x.Visit);
    }

    const string Visible = " and not s.cancelled";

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
                    .Select(s => s.LoadId).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal);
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
                    join unnest($1::text[], $2::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + Visible;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId)
                    .Distinct(StringComparer.Ordinal).Chunk(size))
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
                args = [images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct(StringComparer.Ordinal).ToArray()];
                break;
            default:
                return false;
        }
        var cursor = "";
        var n = args.Length;
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>${n + 1} order by root limit ${n + 2}",
                [.. args, cursor, size]);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }

    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    protected sealed record EquipmentPage(Dictionary<string, string?> Primary, ILookup<string, AssignedUnit> Extra);

    protected async Task<EquipmentPage> Units(LoadRow[] loads)
    {
        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments
            where load_id=any($1) order by id collate "C"
            """, loads.Select(l => l.Id).ToArray(),
            r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var keys = loads.Select(l => l.EquipmentId).OfType<string>().Union(assignments.Select(a => a.EquipmentId),
            StringComparer.Ordinal).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct(StringComparer.Ordinal).ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        return new(loads.ToDictionary(l => l.Id, l => l.EquipmentId == null ? null : Name(l.EquipmentId)),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .ToLookup(a => a.LoadId, a => new AssignedUnit(a.Id, a.EquipmentId, Name(a.EquipmentId))));
    }

    protected sealed record NoteRow(string Id, string LoadId, string Name);
    protected Task<NoteRow[]> Notes(IReadOnlyList<string> ids) => Read("""
        select n.id,s.load_id,n.name from dispatch_notes n join shipments s on s.id=n.shipment_id
        where s.load_id=any($1) order by n.id collate "C"
        """, ids, r => new NoteRow(r.GetString(0), r.GetString(1), r.GetString(2)));
}
