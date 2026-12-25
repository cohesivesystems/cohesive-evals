using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<Document>(sql, db, name, size), ISearch;


public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<RouteDocument>(sql, db, name, size)
{
    protected override string View => "route:" + name;

    protected override bool Accepts(object? change) =>
        change is Load or Customer or Stop or Facility or FacilityAlias;

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId)>();
        await using (var command = Command("select id,reference,customer_id from loads where id=any($1)", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string));
        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled order by sequence,id collate "C"
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var customers = (await Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var customerOf = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var pairs = stops.Where(s => customerOf.ContainsKey(s.LoadId) && facilities.ContainsKey(s.FacilityId))
            .Select(s => (Customer: customerOf[s.LoadId], s.FacilityId)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[],$2::text[]) p(c,f) on a.customer_id=p.c and a.facility_id=p.f
            """, pairs.Select(p => p.Customer).ToArray(), r => (C: r.GetString(0), F: r.GetString(1), N: r.GetString(2)),
            (object)pairs.Select(p => p.FacilityId).ToArray()))
            .ToDictionary(a => (a.C, a.F), a => a.N);
        string? NameFor(Stop s) =>
            !facilities.TryGetValue(s.FacilityId, out var fn) ? null
            : customerOf.TryGetValue(s.LoadId, out var c) && aliases.TryGetValue((c, s.FacilityId), out var an) ? an : fn;
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, NameFor(s)));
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

    protected virtual string View => name;
    protected virtual bool Accepts(object? change) => true;

    async Task<Guid> Published() =>
        await Command("select id from builds where name=$1 and last_root is null", View)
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
        await using var start = Command("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, View);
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
            await Command("update builds set last_root=$2 where id=$1", scope, cursor).ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", View).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (!Accepts(after ?? before)) return;
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent
                or Stop
                or EquipmentAssignment
                :
                var ids = new object?[] { before, after }.OfType<object>().Where(o => o is not Stop { Cancelled: true }).Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = new object?[] { before, after }.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray();
                var noteOwners = await Keys(
                    "select distinct load_id from shipments where id=any($1) order by load_id", (object)shipmentIds);
                foreach (var batch in noteOwners.Chunk(size))
                    await Replace(scope, batch);
                break;
            case FacilityAlias alias:
                var pairs = new[] { before as FacilityAlias, after as FacilityAlias }.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var present = await Names("facilities", pairs.Select(p => p.FacilityId));
                var flat = pairs.Where(p => present.ContainsKey(p.FacilityId))
                    .SelectMany(p => new[] { p.CustomerId, p.FacilityId }).ToArray();
                if (flat.Length > 0)
                    await RefreshOwners(scope, flat, """
                        select distinct s.load_id from stops s join loads l on l.id=s.load_id
                        join customers c on c.id=l.customer_id
                        where not s.cancelled and exists(select 1 from generate_series(0, cardinality($1::text[])/2-1) i
                            where ($1::text[])[i*2+1]=l.customer_id and ($1::text[])[i*2+2]=s.facility_id)
                        and s.load_id>$2 order by s.load_id limit $3
                        """);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and not s.cancelled and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select id from (
                        select l.id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1
                        union select a.load_id from equipment_assignments a join equipment e on e.id=a.equipment_id
                        join loads l on l.id=a.load_id where e.type_id=$1) x
                    where id>$2 order by id limit $3
                    """);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from (
                        select id from loads where equipment_id=$1
                        union select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                        where a.equipment_id=$1) x
                    where id>$2 order by id limit $3
                    """);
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
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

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

    protected virtual async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CarrierId, string? CustomerId, string? EquipmentId)>();
        await using (var command = Command(
            "select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string, rows[4] as string));
        var owners = loads.Select(l => l.Id).ToArray();

        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled order by sequence,id collate "C"
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\"",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = (await Read("""
            select s.load_id,n.id,n.name from dispatch_notes n join shipments s on s.id=n.shipment_id
            where s.load_id=any($1) order by n.id collate "C"
            """, owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(x => x.Owner, x => x.Value);
        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) order by id collate "C"
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));

        var carriers = (await Read("select id,name from carriers where id=any($1)",
            loads.Select(l => l.CarrierId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1), External: r[2] as string, Manager: r[3] as string)))
            .ToDictionary(x => x.Id);
        var managerNames = (await Read("select id,name from account_managers where id=any($1)",
            customers.Values.Select(c => c.Manager).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);

        var equipmentKeys = loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))
            .OfType<string>().Distinct().ToArray();
        var equipment = (await Read("select id,type_id from equipment where id=any($1)", equipmentKeys,
            r => (Id: r.GetString(0), Type: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Type);
        var typeNames = (await Read("select id,name from equipment_types where id=any($1)",
            equipment.Values.Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        string? TypeOf(string? equipmentId) =>
            equipmentId != null && equipment.TryGetValue(equipmentId, out var t) ? typeNames.GetValueOrDefault(t) : null;

        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        var customerOf = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var pairs = stops.Where(s => customerOf.ContainsKey(s.LoadId) && facilities.ContainsKey(s.FacilityId))
            .Select(s => (Customer: customerOf[s.LoadId], s.FacilityId)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[],$2::text[]) p(c,f) on a.customer_id=p.c and a.facility_id=p.f
            """, pairs.Select(p => p.Customer).ToArray(), r => (C: r.GetString(0), F: r.GetString(1), N: r.GetString(2)),
            (object)pairs.Select(p => p.FacilityId).ToArray()))
            .ToDictionary(a => (a.C, a.F), a => a.N);
        string? NameFor(Stop s) =>
            !facilities.TryGetValue(s.FacilityId, out var fn) ? null
            : customerOf.TryGetValue(s.LoadId, out var c) && aliases.TryGetValue((c, s.FacilityId), out var an) ? an : fn;
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, NameFor(s)));
        var extra = assignments.GroupBy(a => a.LoadId).ToDictionary(g => g.Key, g => g
            .OrderBy(a => a.Id, StringComparer.Ordinal)
            .Select(a => new AssignedUnit(a.Id, a.EquipmentId, TypeOf(a.EquipmentId))).ToArray());

        await Save(scope, ids, loads.Select(l =>
        {
            var hasCust = l.CustomerId != null && customers.ContainsKey(l.CustomerId);
            var cust = hasCust ? customers[l.CustomerId!] : default;
            var hasCarrier = l.CarrierId != null && carriers.ContainsKey(l.CarrierId);
            return new Document(l.Id, l.Reference,
                hasCarrier ? carriers[l.CarrierId!] : null,
                hasCust ? cust.Name : null,
                TypeOf(l.EquipmentId),
                hasCust ? preferences.GetValueOrDefault(l.CustomerId!) : null,
                hasCarrier ? profiles.GetValueOrDefault(l.CarrierId!) : null,
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                hasCust ? cust.External : null,
                hasCust && cust.Manager != null ? managerNames.GetValueOrDefault(cust.Manager) : null,
                extra.GetValueOrDefault(l.Id) ?? []);
        }));
    }

    protected async Task Save<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}

// Application code included in both submissions. SQL readers cap each logical
// source before assembly, including when more than one path needs its keys.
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

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

}
