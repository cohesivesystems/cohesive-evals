using System.Text.Json;
using MongoDB.Bson;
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
        var scope = await Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case DispatchNote:
                var sids = new object?[] { before, after }.OfType<DispatchNote>().Select(x => x.ShipmentId).Distinct().ToArray();
                var nowners = await Keys("select distinct load_id from shipments where id=any($1) order by load_id", (object)sids);
                foreach (var batch in nowners.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Stop or Shipment or TrackingEvent:
                var ids = new object?[] { before, after }.OfType<object>().Where(x => x is not Stop { Cancelled: true }).Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and not s.cancelled and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case FacilityAlias:
                var ap = new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(x => (x.CustomerId, x.FacilityId)).Distinct().ToArray();
                var present = await Names("facilities", ap.Select(x => x.FacilityId));
                ap = ap.Where(x => present.ContainsKey(x.FacilityId)).ToArray();
                if (ap.Length == 0)
                    break;
                string aCursor = "";
                while (true)
                {
                    var found = await Keys("""
                        select distinct l.id from loads l join customers u on u.id=l.customer_id
                        join stops s on s.load_id=l.id and not s.cancelled
                        join unnest($1::text[],$2::text[]) p(c,f) on p.c=l.customer_id and p.f=s.facility_id
                        where l.id>$3 order by l.id limit $4
                        """, ap.Select(x => x.CustomerId).ToArray(), ap.Select(x => x.FacilityId).ToArray(), aCursor, size);
                    if (found.Length == 0)
                        break;
                    await Replace(scope, found);
                    aCursor = found[^1];
                }
                break;
            case EquipmentAssignment:
                var lo = new object?[] { before, after }.OfType<EquipmentAssignment>().Select(x => x.LoadId).Distinct();
                foreach (var batch in lo.Chunk(size))
                    await Replace(scope, batch);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select id from (
                      select l.id from equipment e join loads l on l.equipment_id=e.id where e.type_id=$1
                      union
                      select a.load_id from equipment e join equipment_assignments a on a.equipment_id=e.id
                        join loads l on l.id=a.load_id where e.type_id=$1) q
                    where id>$2 order by id limit $3
                    """);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from (
                      select id from loads where equipment_id=$1
                      union
                      select a.load_id from equipment_assignments a join loads l on l.id=a.load_id where a.equipment_id=$1) q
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
            case AccountManager am:
                await RefreshOwners(scope, am.Id, """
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
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshOwners(Guid scope, string key, string query)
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

    async Task<List<T>> Children<T>(string query, string[] owners, Func<NpgsqlDataReader, T> read, bool cap = true)
    {
        List<T> items = [];
        if (owners.Length == 0)
            return items;
        await using var command = Command(query, (object)owners);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (cap && items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<string, string?>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<BsonDocument>(collection)
            .Find(Builders<BsonDocument>.Filter.In("_id", ids)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        var result = new Dictionary<string, string?>();
        foreach (var r in rows)
            result[r["_id"].AsString] = r.TryGetValue("Name", out var n) && n.IsString ? n.AsString : null;
        return result;
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await Children("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, ids, r => (Id: r.GetString(0), Reference: r.GetString(1), CarrierId: r[2] as string,
                CustomerId: r[3] as string, EquipmentId: r[4] as string), false);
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
        var assigns = await Children("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));

        string[] Keys2(IEnumerable<string?> k) => k.OfType<string>().Distinct().ToArray();
        var carriers = (await Children("select id,name from carriers where id=any($1) limit 101",
            Keys2(loads.Select(l => l.CarrierId)), r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        var customers = (await Children("select id,name,external_reference,manager_id from customers where id=any($1) limit 101",
            Keys2(loads.Select(l => l.CustomerId)),
            r => (Id: r.GetString(0), Name: r.GetString(1), Ref: r[2] as string, Mgr: r[3] as string))).ToDictionary(x => x.Id);
        var managers = (await Children("select id,name from account_managers where id=any($1) limit 101",
            Keys2(customers.Values.Select(c => c.Mgr)), r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        var equipment = (await Children("select id,type_id from equipment where id=any($1) limit 101",
            Keys2(loads.Select(l => l.EquipmentId).Concat(assigns.Select(a => a.EquipmentId))),
            r => (Id: r.GetString(0), Type: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Type);
        var types = (await Children("select id,name from equipment_types where id=any($1) limit 101",
            Keys2(equipment.Values), r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        string? TypeOf(string? eid) => eid != null && equipment.TryGetValue(eid, out var t) && types.TryGetValue(t, out var n) ? n : null;

        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var customerOf = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var pairs = stops.Where(x => customerOf.ContainsKey(x.LoadId) && facilities.ContainsKey(x.FacilityId))
            .Select(x => (C: customerOf[x.LoadId], F: x.FacilityId)).Distinct().ToArray();
        var aliases = new Dictionary<(string, string), string>();
        if (pairs.Length > 0)
        {
            await using var ac = Command("""
                select customer_id,facility_id,name from facility_aliases
                where (customer_id,facility_id) in (select * from unnest($1::text[],$2::text[])) limit 101
                """, pairs.Select(x => x.C).ToArray(), pairs.Select(x => x.F).ToArray());
            await using var ar = await ac.ExecuteReaderAsync();
            while (await ar.ReadAsync())
            {
                if (aliases.Count == 100)
                    throw new InvalidOperationException("Exceeded source row limit.");
                aliases[(ar.GetString(0), ar.GetString(1))] = ar.GetString(2);
            }
        }
        string? FacName(Stop x) =>
            !facilities.TryGetValue(x.FacilityId, out var fname) ? null
            : customerOf.TryGetValue(x.LoadId, out var cid) && aliases.TryGetValue((cid, x.FacilityId), out var al) ? al
            : fname;
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacName(s)));
        var extra = assigns.ToLookup(a => a.LoadId, a => new AssignedUnit(a.Id, a.EquipmentId, TypeOf(a.EquipmentId)));
        var documents = loads.Select(l =>
        {
            var has = l.CustomerId != null && customers.ContainsKey(l.CustomerId);
            var cust = has ? customers[l.CustomerId!] : default;
            return new Document(l.Id, l.Reference,
                l.CarrierId != null && carriers.TryGetValue(l.CarrierId, out var cn) ? cn : null,
                has ? cust.Name : null, TypeOf(l.EquipmentId),
                has ? preferences.GetValueOrDefault(cust.Id) : null,
                l.CarrierId != null && carriers.ContainsKey(l.CarrierId) ? profiles.GetValueOrDefault(l.CarrierId) : null,
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                has ? cust.Ref : null,
                has && cust.Mgr != null && managers.TryGetValue(cust.Mgr, out var mn) ? mn : null,
                extra[l.Id].ToArray());
        }).ToArray();
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        if (documents.Length > 0)
            await Command("""
                INSERT INTO documents SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}

public sealed class RouteSearch
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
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

    public async Task<RouteDocument?> GetAsync(string id)
    {
        var body = await Command("select body from documents where scope=$1 and root=$2", await Published(), id)
            .ExecuteScalarAsync();
        return body is string json ? JsonSerializer.Deserialize<RouteDocument>(json) : null;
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
        var scope = await Published();
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop:
                var ids = new object?[] { before, after }.OfType<Stop>()
                    .Where(x => !x.Cancelled).Select(x => x.LoadId).Distinct();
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
                var ap = new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(x => (x.CustomerId, x.FacilityId)).Distinct().ToArray();
                var present = await Names(ap.Select(x => x.FacilityId));
                ap = ap.Where(x => present.ContainsKey(x.FacilityId)).ToArray();
                if (ap.Length == 0)
                    break;
                string aCursor = "";
                while (true)
                {
                    var found = await Keys("""
                        select distinct l.id from loads l join customers u on u.id=l.customer_id
                        join stops s on s.load_id=l.id and not s.cancelled
                        join unnest($1::text[],$2::text[]) p(c,f) on p.c=l.customer_id and p.f=s.facility_id
                        where l.id>$3 order by l.id limit $4
                        """, ap.Select(x => x.CustomerId).ToArray(), ap.Select(x => x.FacilityId).ToArray(), aCursor, size);
                    if (found.Length == 0)
                        break;
                    await Replace(scope, found);
                    aCursor = found[^1];
                }
                break;
            default:
                break;
        }
        await change.CommitAsync();
    }

    async Task RefreshOwners(Guid scope, string key, string query)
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

    async Task<List<T>> Children<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read, bool cap = true)
    {
        List<T> items = [];
        if (keys.Length == 0)
            return items;
        await using var command = Command(query, (object)keys);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (cap && items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<string, string?>> Names(IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<BsonDocument>("facilities")
            .Find(Builders<BsonDocument>.Filter.In("_id", ids)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        var result = new Dictionary<string, string?>();
        foreach (var r in rows)
            result[r["_id"].AsString] = r.TryGetValue("Name", out var n) && n.IsString ? n.AsString : null;
        return result;
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await Children("select id,reference,customer_id from loads where id=any($1)", ids,
            r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string), false);
        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await Children("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
            order by sequence,id collate "C" limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var customers = (await Children("select id,name from customers where id=any($1) limit 101",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(x => x.Id, x => x.Name);
        var facilities = await Names(stops.Select(s => s.FacilityId));
        var customerOf = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var pairs = stops.Where(x => customerOf.ContainsKey(x.LoadId) && facilities.ContainsKey(x.FacilityId))
            .Select(x => (C: customerOf[x.LoadId], F: x.FacilityId)).Distinct().ToArray();
        var aliases = new Dictionary<(string, string), string>();
        if (pairs.Length > 0)
        {
            await using var ac = Command("""
                select customer_id,facility_id,name from facility_aliases
                where (customer_id,facility_id) in (select * from unnest($1::text[],$2::text[])) limit 101
                """, pairs.Select(x => x.C).ToArray(), pairs.Select(x => x.F).ToArray());
            await using var ar = await ac.ExecuteReaderAsync();
            while (await ar.ReadAsync())
            {
                if (aliases.Count == 100)
                    throw new InvalidOperationException("Exceeded source row limit.");
                aliases[(ar.GetString(0), ar.GetString(1))] = ar.GetString(2);
            }
        }
        string? FacName(Stop x) =>
            !facilities.TryGetValue(x.FacilityId, out var fname) ? null
            : customerOf.TryGetValue(x.LoadId, out var cid) && aliases.TryGetValue((cid, x.FacilityId), out var al) ? al
            : fname;
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacName(s)));
        var documents = loads.Select(l => new RouteDocument(l.Id, l.Reference,
            l.CustomerId != null && customers.TryGetValue(l.CustomerId, out var cn) ? cn : null,
            visits[l.Id].ToArray())).ToArray();
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        if (documents.Length > 0)
            await Command("""
                INSERT INTO documents SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
