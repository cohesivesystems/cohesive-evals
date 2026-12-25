using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public abstract class ViewBase
{
    protected readonly NpgsqlConnection sql;
    protected readonly string name;
    protected readonly int size;
    protected readonly IMongoDatabase db;

    protected ViewBase(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.db = db;
    }

    protected NpgsqlCommand Command(string text, params object[] values)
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

    protected async Task<Guid> Published() =>
        await Command("select id from builds where name=$1 and last_root is null", name)
            .ExecuteScalarAsync() is Guid id ? id : throw new InvalidOperationException("No published view.");

    protected async Task<string[]> Keys(string query, params object[] args)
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

    protected async Task RefreshAliases(Guid scope, (string Customer, string Facility)[] pairs)
    {
        var done = new HashSet<string>(StringComparer.Ordinal);
        foreach (var (customer, facility) in pairs)
        {
            if (await Command("select 1 from customers where id=$1", customer).ExecuteScalarAsync() is null)
                continue;
            if (!await db.GetCollection<Item>("facilities").Find(i => i.Id == facility).Limit(1).AnyAsync())
                continue;
            string cursor = "";
            while (true)
            {
                var ids = await Keys("""
                    select l.id from loads l where l.customer_id=$1 and l.id>$3
                    and exists(select 1 from stops s where s.load_id=l.id and s.facility_id=$2 and not s.cancelled)
                    order by l.id limit $4
                    """, customer, facility, cursor, size);
                if (ids.Length == 0)
                    break;
                cursor = ids[^1];
                var fresh = ids.Where(done.Add).ToArray();
                if (fresh.Length > 0)
                    await Replace(scope, fresh);
            }
        }
    }

    protected async Task<Dictionary<(string, string), string>> Aliases(IEnumerable<(string Customer, string Facility)> wanted)
    {
        var pairs = wanted.Distinct().ToArray();
        Dictionary<(string, string), string> result = [];
        if (pairs.Length == 0)
            return result;
        await using var command = Command("""
            select customer_id,facility_id,name from facility_aliases
            where (customer_id,facility_id) in (select * from unnest($1::text[],$2::text[])) limit 101
            """, (object)pairs.Select(p => p.Customer).ToArray(), (object)pairs.Select(p => p.Facility).ToArray());
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (result.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            result[(rows.GetString(0), rows.GetString(1))] = rows.GetString(2);
        }
        return result;
    }

    protected async Task<List<T>> Children<T>(string query, string[] owners, Func<NpgsqlDataReader, T> read)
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

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }
    protected abstract Task Replace(Guid scope, string[] ids);
}

public sealed class Search : ViewBase, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators) : base(sql, db, name, size) { }

    public async Task<Document?> GetAsync(string id)
    {
        var body = await Command("select body from documents where scope=$1 and root=$2", await Published(), id)
            .ExecuteScalarAsync();
        return body is string json ? JsonSerializer.Deserialize<Document>(json) : null;
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or DispatchNote or EquipmentAssignment:
                var imgs = new object?[] { before, after }.OfType<object>()
                    .Where(o => o is not Stop { Cancelled: true }).ToArray();
                var direct = imgs.Where(o => o is not DispatchNote).Select(Owner);
                var shipIds = imgs.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct(StringComparer.Ordinal).ToArray();
                var viaShip = shipIds.Length == 0 ? [] : await Keys(
                    "select load_id from shipments where id=any($1)", (object)shipIds);
                var ids = direct.Concat(viaShip).Distinct(StringComparer.Ordinal).ToArray();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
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
                      select l.id from loads l where l.equipment_id=$1
                      union
                      select l.id from equipment_assignments a join loads l on l.id=a.load_id where a.equipment_id=$1) x
                    where id>$2 order by id limit $3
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
            case AccountManager m:
                await RefreshOwners(scope, m.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences prefs:
                await RefreshOwners(scope, prefs.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                await RefreshAliases(scope, new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray());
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

    protected override async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select l.id,l.reference,c.id,c.name,u.id,u.name,u.external_reference,m.name,l.equipment_id from loads l
            left join carriers c on c.id=l.carrier_id left join customers u on u.id=l.customer_id left join account_managers m on m.id=u.manager_id
            where l.id=any($1)
            """;
        var loads = new List<(string Id, string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? CustRef, string? Manager, string? EquipmentId)>();
        await using (var rows = await Command(roots, (object)ids).ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string,
                    rows[4] as string, rows[5] as string, rows[6] as string, rows[7] as string, rows[8] as string));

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
        var notes = (await Children("""
            select s.load_id,n.id,n.name from dispatch_notes n join shipments s on s.id=n.shipment_id
            where s.load_id=any($1) order by n.id collate "C" limit 101
            """, owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(x => x.Owner, x => x.Value);
        var assigned = await Children("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => (Id: r.GetString(0), Load: r.GetString(1), Unit: r.GetString(2)));
        var unitKeys = loads.Select(l => l.EquipmentId).OfType<string>().Concat(assigned.Select(a => a.Unit))
            .Distinct(StringComparer.Ordinal).ToArray();
        var units = (await Children("select id,type_id from equipment where id=any($1) order by id collate \"C\" limit 101",
            unitKeys, r => (Id: r.GetString(0), Type: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Type);
        var typeKeys = units.Values.Distinct(StringComparer.Ordinal).ToArray();
        var types = (await Children("select id,name from equipment_types where id=any($1) order by id collate \"C\" limit 101",
            typeKeys, r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        string? TypeOf(string? unit) => unit != null && units.TryGetValue(unit, out var t)
            && types.TryGetValue(t, out var n) ? n : null;
        var extra = assigned.ToLookup(a => a.Load, a => new AssignedUnit(a.Id, a.Unit, TypeOf(a.Unit)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", loads.Where(l => l.Customer != null).Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Where(l => l.Carrier != null).Select(l => l.CarrierId));
        var custOf = loads.Where(l => l.Customer != null && l.CustomerId != null).ToDictionary(l => l.Id, l => l.CustomerId);
        var aliases = await Aliases(stops.Where(s => facilities.ContainsKey(s.FacilityId)
                && custOf.GetValueOrDefault(s.LoadId) != null)
            .Select(s => (custOf[s.LoadId]!, s.FacilityId)));
        string? FacName(Stop s)
        {
            if (!facilities.TryGetValue(s.FacilityId, out var n))
                return null;
            var c = custOf.GetValueOrDefault(s.LoadId);
            return c != null && aliases.TryGetValue((c, s.FacilityId), out var a) ? a : n;
        }
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacName(s)));
        var documents = loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer, TypeOf(l.EquipmentId),
            l.Customer == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.Carrier == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
            l.CustRef, l.Manager, extra[l.Id].ToArray()));
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}

public sealed class RouteSearch : ViewBase
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, "route:" + name, size) { }


    public async Task<RouteDocument?> GetAsync(string id)
    {
        var body = await Command("select body from documents where scope=$1 and root=$2", await Published(), id)
            .ExecuteScalarAsync();
        return body is string json ? JsonSerializer.Deserialize<RouteDocument>(json) : null;
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if ((after ?? before) is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop:
                var ids = new object?[] { before, after }.OfType<Stop>().Where(s => !s.Cancelled)
                    .Select(s => s.LoadId).Distinct(StringComparer.Ordinal).ToArray();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and not s.cancelled and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case Customer c:
                await RefreshOwners(scope, c.Id,
                    "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
            case FacilityAlias:
                await RefreshAliases(scope, new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray());
                break;
        }
        await change.CommitAsync();
    }

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId, string? Customer)>();
        await using (var rows = await Command("""
            select l.id,l.reference,u.id,u.name from loads l left join customers u on u.id=l.customer_id
            where l.id=any($1)
            """, (object)ids).ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string));
        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await Children("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id collate "C" limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var custOf = loads.Where(l => l.Customer != null).ToDictionary(l => l.Id, l => l.CustomerId!);
        var aliases = await Aliases(stops.Where(s => facilities.ContainsKey(s.FacilityId) && custOf.ContainsKey(s.LoadId))
            .Select(s => (custOf[s.LoadId], s.FacilityId)));
        string? FacName(Stop s)
        {
            if (!facilities.TryGetValue(s.FacilityId, out var n))
                return null;
            return custOf.TryGetValue(s.LoadId, out var c) && aliases.TryGetValue((c, s.FacilityId), out var a) ? a : n;
        }
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacName(s)));
        var documents = loads.Select(l => new RouteDocument(l.Id, l.Reference, l.Customer, visits[l.Id].ToArray()));
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
