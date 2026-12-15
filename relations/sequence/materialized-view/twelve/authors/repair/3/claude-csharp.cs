using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int Cap = 100;
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoCollection<Facility> facilities;
    readonly IMongoCollection<Preferences> preferences;
    readonly IMongoCollection<Profile> profiles;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        facilities = db.GetCollection<Facility>("facilities");
        preferences = db.GetCollection<Preferences>("preferences");
        profiles = db.GetCollection<Profile>("profiles");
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
            .ExecuteScalarAsync() is Guid id ? id : throw new InvalidOperationException("No published view; initial backfill required.");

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
            cursor = row.GetString(1);
        }
        while (true)
        {
            var ids = await Keys("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
                break;
            await using (var page = await sql.BeginTransactionAsync())
            {
                await Replace(scope, ids);
                await Command("update builds set last_root=$2 where id=$1", scope, ids[^1]).ExecuteNonQueryAsync();
                await page.CommitAsync();
            }
            cursor = ids[^1];
            if (ids.Length < size)
                break;
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", name).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    const string ByLoadKey = "select id from loads where {0}=$1 and id>$2 order by id limit $3";

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        var images = new object?[] { before, after }.Where(x => x != null).ToArray();
        IEnumerable<string> Owners(Func<object, string> f) => images.Select(f!).Distinct();
        switch (after ?? (object?)before)
        {
            case Load:
                foreach (var batch in Owners(x => ((Load)x).Id).Chunk(size))
                    await Replace(scope, batch);
                break;
            case Stop:
                foreach (var batch in Owners(x => ((Stop)x).LoadId).Chunk(size))
                    await Replace(scope, batch);
                break;
            case Shipment:
                foreach (var batch in Owners(x => ((Shipment)x).LoadId).Chunk(size))
                    await Replace(scope, batch);
                break;
            case TrackingEvent:
                foreach (var batch in Owners(x => ((TrackingEvent)x).LoadId).Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                foreach (var batch in Owners(x => ((DispatchNote)x).LoadId).Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility:
                foreach (var k in Owners(x => ((Facility)x).Id))
                    await RefreshOwners(scope, k, """
                        select s.load_id from stops s join loads l on l.id=s.load_id
                        where s.facility_id=$1 and s.load_id>$2 group by s.load_id order by s.load_id limit $3
                        """);
                break;
            case Carrier:
                foreach (var k in Owners(x => ((Carrier)x).Id))
                    await RefreshOwners(scope, k, string.Format(ByLoadKey, "carrier_id"));
                break;
            case Profile:
                foreach (var k in Owners(x => ((Profile)x).Id))
                    await RefreshOwners(scope, k, string.Format(ByLoadKey, "carrier_id"));
                break;
            case Customer:
                foreach (var k in Owners(x => ((Customer)x).Id))
                    await RefreshOwners(scope, k, string.Format(ByLoadKey, "customer_id"));
                break;
            case Preferences:
                foreach (var k in Owners(x => ((Preferences)x).Id))
                    await RefreshOwners(scope, k, string.Format(ByLoadKey, "customer_id"));
                break;
            case Equipment:
                foreach (var k in Owners(x => ((Equipment)x).Id))
                    await RefreshOwners(scope, k, string.Format(ByLoadKey, "equipment_id"));
                break;
            case EquipmentType:
                foreach (var k in Owners(x => ((EquipmentType)x).Id))
                    await RefreshOwners(scope, k, """
                        select l.id from loads l join equipment e on e.id=l.equipment_id
                        where e.type_id=$1 and l.id>$2 order by l.id limit $3
                        """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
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
            if (ids.Length < size)
                return;
        }
    }

    static string? Str(NpgsqlDataReader r, int i) => r.IsDBNull(i) ? null : r.GetString(i);

    async Task<List<(string Id, string LoadId, string Name)>> Children(string table, string[] ids)
    {
        List<(string, string, string)> list = [];
        await using var query = Command($"select id,load_id,name from {table} where load_id=any($1) limit 101", (object)ids);
        await using var rows = await query.ExecuteReaderAsync();
        while (await rows.ReadAsync())
            list.Add((rows.GetString(0), rows.GetString(1), Str(rows, 2) ?? ""));
        if (list.Count > Cap)
            throw new InvalidOperationException($"{table} page exceeds the source row limit.");
        return list;
    }

    static async Task<Dictionary<string, string?>> Lookup<T>(IMongoCollection<T> col, IEnumerable<string> keys,
        Func<T, string> id, Func<T, string?> nm)
    {
        var distinct = keys.Distinct().ToArray();
        if (distinct.Length == 0)
            return [];
        var found = await col.Find(Builders<T>.Filter.In("_id", distinct)).Limit(Cap + 1).ToListAsync();
        if (found.Count > Cap)
            throw new InvalidOperationException("Lookup exceeds the source row limit.");
        var map = new Dictionary<string, string?>();
        foreach (var f in found)
            map[id(f)] = nm(f);
        return map;
    }

    async Task Replace(Guid scope, string[] ids)
    {
        ids = ids.Distinct().ToArray();
        var loads = new Dictionary<string, (string Ref, string? Carrier, string? CarrierId, string? Customer,
            string? CustomerId, string? Type)>();
        await using (var rows = await Command("""
            select l.id,l.reference,c.name,c.id,cu.name,cu.id,t.name
            from loads l left join carriers c on c.id=l.carrier_id
            left join customers cu on cu.id=l.customer_id
            left join equipment e on e.id=l.equipment_id
            left join equipment_types t on t.id=e.type_id
            where l.id=any($1)
            """, (object)ids).ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(rows.GetString(0), (Str(rows, 1) ?? "", Str(rows, 2), Str(rows, 3), Str(rows, 4), Str(rows, 5), Str(rows, 6)));

        var documents = new List<Document>();
        if (loads.Count > 0)
        {
            var keys = loads.Keys.ToArray();
            List<Stop> stops = [];
            await using (var query = Command("""
                select id,load_id,sequence,facility_id from stops where load_id=any($1) limit 101
                """, (object)keys))
            await using (var rows = await query.ExecuteReaderAsync())
                while (await rows.ReadAsync())
                    stops.Add(new(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), Str(rows, 3) ?? ""));
            if (stops.Count > Cap)
                throw new InvalidOperationException("Stop page exceeds the source row limit.");
            var ships = await Children("shipments", keys);
            var events = await Children("tracking_events", keys);
            var notes = await Children("dispatch_notes", keys);

            var fac = await Lookup(facilities, stops.Select(s => s.FacilityId).Where(s => s != ""), f => f.Id, f => f.Name);
            var pref = await Lookup(preferences, loads.Values.Where(v => v.CustomerId != null).Select(v => v.CustomerId!), f => f.Id, f => f.Name);
            var prof = await Lookup(profiles, loads.Values.Where(v => v.CarrierId != null).Select(v => v.CarrierId!), f => f.Id, f => f.Name);

            Item[] Items(List<(string Id, string LoadId, string Name)> src, string id) =>
                src.Where(x => x.LoadId == id).OrderBy(x => x.Id, StringComparer.Ordinal)
                    .Select(x => new Item(x.Id, x.Name)).ToArray();

            foreach (var (id, v) in loads.OrderBy(p => p.Key, StringComparer.Ordinal))
                documents.Add(new Document(id, v.Ref, v.Carrier, v.Customer, v.Type,
                    v.CustomerId == null ? null : pref.GetValueOrDefault(v.CustomerId),
                    v.CarrierId == null ? null : prof.GetValueOrDefault(v.CarrierId),
                    stops.Where(s => s.LoadId == id).OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
                        .Select(s => new Visit(s.Id, s.Sequence, fac.GetValueOrDefault(s.FacilityId))).ToArray(),
                    Items(ships, id), Items(events, id), Items(notes, id)));
        }
        await Command("delete from documents where scope=$1 and root=any($2)", scope, (object)ids).ExecuteNonQueryAsync();
        if (documents.Count > 0)
            await Command("""
                INSERT INTO documents (scope,root,body) select $1, t.r, t.b::jsonb from unnest($2::text[],$3::text[]) as t(r,b)
                """, scope, (object)documents.Select(d => d.Id).ToArray(),
                (object)documents.Select(d => JsonSerializer.Serialize(d)).ToArray()).ExecuteNonQueryAsync();
    }
}
