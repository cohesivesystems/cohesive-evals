using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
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

    public async Task<Document?> GetAsync(string id)
    {
        var body = await Command("select body from documents where scope=$1 and root=$2", await Published(), id)
            .ExecuteScalarAsync();
        return body is string json ? JsonSerializer.Deserialize<Document>(json) : null;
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
        seen = new(StringComparer.Ordinal);
        var scope = await Published();

        switch (after ?? before)
        {
            case Load load:
                await Refresh(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or DispatchNote:
                var ids = new object?[] { before, after }.OfType<object>().Where(o => o is not Stop { Cancelled: true }).Select(Owner).Distinct(StringComparer.Ordinal);
                foreach (var batch in ids.Chunk(size))
                    await Refresh(scope, batch);
                break;
            case EquipmentAssignment:
                var aowners = new object?[] { before, after }.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct();
                foreach (var batch in aowners.Chunk(size))
                    await Refresh(scope, batch);
                break;
            case FacilityAlias:
                var pairs = new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var present = (await Names("facilities", pairs.Select(p => (string?)p.FacilityId))).Keys.ToHashSet();
                foreach (var (cust, fac) in pairs)
                    if (present.Contains(fac))
                        await RefreshOwners(scope, new[] { cust, fac }, """
                            select l.id from loads l join customers c on c.id=l.customer_id
                            where c.id=($1::text[])[1] and l.id>$2
                              and exists(select 1 from stops s where s.load_id=l.id and not s.cancelled and s.facility_id=($1::text[])[2])
                            order by l.id limit $3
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
                        select l.id from equipment e join loads l on l.equipment_id=e.id where e.type_id=$1
                        union
                        select l.id from equipment e join equipment_assignments a on a.equipment_id=e.id
                            join loads l on l.id=a.load_id where e.type_id=$1) x
                    where id>$2 order by id limit $3
                    """);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from (
                        select id from loads where equipment_id=$1
                        union
                        select l.id from equipment_assignments a join loads l on l.id=a.load_id where a.equipment_id=$1) x
                    where id>$2 order by id limit $3
                    """);
                break;
            case Carrier c:
                await Direct("carrier_id", c.Id);
                break;
            case AccountManager am:
                await RefreshOwners(scope, am.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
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
        DispatchNote n => n.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    HashSet<string> seen = new(StringComparer.Ordinal);

    async Task Refresh(Guid scope, string[] ids)
    {
        var fresh = ids.Where(seen.Add).ToArray();
        if (fresh.Length > 0)
            await Replace(scope, fresh);
    }

    async Task RefreshOwners(Guid scope, object key, string query)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, key, cursor, size);
            if (ids.Length == 0)
                return;
            await Refresh(scope, ids);
            cursor = ids[^1];
        }
    }

    async Task<List<T>> Children<T>(string query, string[] owners, Func<NpgsqlDataReader, T> read)
    {
        List<T> items = [];
        if (owners.Length == 0)
            return items;
        await using var command = Command(query, (object)owners);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        await using (var rows = await Command("select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)", (object)ids).ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string, rows[4] as string));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await Children("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id collate "C" limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await Children($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\" limit 101",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var notes = await ReadItems("dispatch_notes");
        var assigns = await Children("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));

        static string[] Distinct(IEnumerable<string?> keys) => keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

        var carriers = (await Children("select id,name from carriers where id=any($1) limit 101",
            Distinct(loads.Select(l => l.CarrierId)), r => (Id: r.GetString(0), Name: r.GetString(1))))
            .ToDictionary(x => x.Id, x => x.Name);
        var customers = (await Children("select id,name,external_reference,manager_id from customers where id=any($1) limit 101",
            Distinct(loads.Select(l => l.CustomerId)),
            r => (Id: r.GetString(0), Name: r.GetString(1), Ref: r[2] as string, Mgr: r[3] as string)))
            .ToDictionary(x => x.Id);
        var managers = (await Children("select id,name from account_managers where id=any($1) limit 101",
            Distinct(customers.Values.Select(c => c.Mgr)), r => (Id: r.GetString(0), Name: r.GetString(1))))
            .ToDictionary(x => x.Id, x => x.Name);
        var equipment = (await Children("select id,type_id from equipment where id=any($1) limit 101",
            Distinct(loads.Select(l => l.EquipmentId).Concat(assigns.Select(a => (string?)a.EquipmentId))),
            r => (Id: r.GetString(0), Type: r[1] as string)))
            .ToDictionary(x => x.Id, x => x.Type);
        var types = (await Children("select id,name from equipment_types where id=any($1) limit 101",
            Distinct(equipment.Values), r => (Id: r.GetString(0), Name: r.GetString(1))))
            .ToDictionary(x => x.Id, x => x.Name);
        string? TypeOf(string? eq) =>
            eq != null && equipment.TryGetValue(eq, out var t) && t != null && types.TryGetValue(t, out var n) ? n : null;

        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var custOf = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var apairs = stops.Where(s => custOf.ContainsKey(s.LoadId) && facilities.ContainsKey(s.FacilityId))
            .Select(s => (C: custOf[s.LoadId], F: s.FacilityId)).Distinct().ToArray();
        var aliases = new Dictionary<(string, string), string>();
        if (apairs.Length > 0)
        {
            await using var ac = Command("""
                select a.customer_id,a.facility_id,a.name from facility_aliases a
                join unnest($1::text[],$2::text[]) p(c,f) on a.customer_id=p.c and a.facility_id=p.f
                limit 101
                """, (object)apairs.Select(p => p.C).ToArray(), (object)apairs.Select(p => p.F).ToArray());
            await using var ar = await ac.ExecuteReaderAsync();
            while (await ar.ReadAsync())
            {
                if (aliases.Count == 100)
                    throw new InvalidOperationException("Exceeded source row limit.");
                aliases[(ar.GetString(0), ar.GetString(1))] = ar.GetString(2);
            }
        }
        string? FacName(Stop s) =>
            !facilities.TryGetValue(s.FacilityId, out var fn) ? null
            : custOf.TryGetValue(s.LoadId, out var cu) && aliases.TryGetValue((cu, s.FacilityId), out var al) ? al : fn;
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacName(s)));
        var units = assigns.ToLookup(a => a.LoadId, a => new AssignedUnit(a.Id, a.EquipmentId, TypeOf(a.EquipmentId)));
        var documents = loads.Select(l =>
        {
            var has = l.CustomerId != null && customers.ContainsKey(l.CustomerId);
            var cu = has ? customers[l.CustomerId!] : default;
            var hasCar = l.CarrierId != null && carriers.ContainsKey(l.CarrierId);
            return new Document(l.Id, l.Reference,
                hasCar ? carriers[l.CarrierId!] : null,
                has ? cu.Name : null, TypeOf(l.EquipmentId),
                has ? preferences.GetValueOrDefault(l.CustomerId!) : null,
                hasCar ? profiles.GetValueOrDefault(l.CarrierId!) : null,
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                has ? cu.Ref : null,
                has && cu.Mgr != null ? managers.GetValueOrDefault(cu.Mgr) : null,
                units[l.Id].ToArray());
        }).ToArray();
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
