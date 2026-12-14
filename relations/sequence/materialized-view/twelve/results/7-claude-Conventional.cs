using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const string NotPublished = "No published view; initial backfill required.";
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
            .ExecuteScalarAsync() is Guid id ? id : throw new InvalidOperationException(NotPublished);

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
        var images = new object?[] { before, after }.Where(x => x != null).ToArray();
        if (images.Length == 0)
            return;
        string[] Owners(Func<object, string?> f) =>
            images.Select(f).Where(x => x != null).Select(x => x!).Distinct().ToArray();
        async Task Direct(string[] ids)
        {
            foreach (var batch in ids.Chunk(size))
                await Replace(scope, batch);
        }
        switch (images[0])
        {
            case Load:
                await Direct(Owners(o => ((Load)o).Id));
                break;
            case Stop:
                await Direct(Owners(o => ((Stop)o).LoadId));
                break;
            case Shipment:
                await Direct(Owners(o => ((Shipment)o).LoadId));
                break;
            case TrackingEvent:
                await Direct(Owners(o => ((TrackingEvent)o).LoadId));
                break;
            case DispatchNote:
                await Direct(Owners(o => ((DispatchNote)o).LoadId));
                break;
            case Facility:
                foreach (var k in Owners(o => ((Facility)o).Id))
                    await RefreshOwners(scope, k, "select load_id from stops where facility_id=$1 and load_id>$2 group by load_id order by load_id limit $3");
                break;
            case Carrier:
                foreach (var k in Owners(o => ((Carrier)o).Id))
                    await RefreshOwners(scope, k, "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
                break;
            case Profile:
                foreach (var k in Owners(o => ((Profile)o).Id))
                    await RefreshOwners(scope, k, "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
                break;
            case Customer:
                foreach (var k in Owners(o => ((Customer)o).Id))
                    await RefreshOwners(scope, k, "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
            case Preferences:
                foreach (var k in Owners(o => ((Preferences)o).Id))
                    await RefreshOwners(scope, k, "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
            case Equipment:
                foreach (var k in Owners(o => ((Equipment)o).Id))
                    await RefreshOwners(scope, k, "select id from loads where equipment_id=$1 and id>$2 order by id limit $3");
                break;
            case EquipmentType:
                foreach (var k in Owners(o => ((EquipmentType)o).Id))
                    await RefreshOwners(scope, k, "select l.id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1 and l.id>$2 order by l.id limit $3");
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
        }
    }

    async Task<List<T>> Children<T>(string query, string[] ids, Func<NpgsqlDataReader, T> read)
    {
        List<T> list = [];
        await using var command = Command(query, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
            list.Add(read(rows));
        if (list.Count > 100)
            throw new InvalidOperationException("Page exceeds the source row limit.");
        return list;
    }

    static async Task<Dictionary<string, string?>> Names<T>(IMongoCollection<T> c, string[] keys,
        Func<T, string> id, Func<T, string?> nm, System.Linq.Expressions.Expression<Func<T, string>> field)
    {
        if (keys.Length == 0)
            return [];
        var found = await c.Find(Builders<T>.Filter.In(field, keys)).Limit(101).ToListAsync();
        if (found.Count > 100)
            throw new InvalidOperationException("Lookup exceeds the source row limit.");
        return found.ToDictionary(id, nm);
    }

    static string[] Distinct(IEnumerable<string?> xs) => xs.Where(x => x != null).Select(x => x!).Distinct().ToArray();

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select l.id,l.reference,l.carrier_id,l.customer_id,c.name,cu.name,t.name
            from loads l
            left join carriers c on c.id=l.carrier_id
            left join customers cu on cu.id=l.customer_id
            left join equipment e on e.id=l.equipment_id
            left join equipment_types t on t.id=e.type_id
            where l.id=any($1)
            """;
        var loads = new Dictionary<string, (string Ref, string? CarrierId, string? CustomerId, string? Carrier, string? Customer, string? Type)>();
        await using (var cmd = Command(roots, (object)ids))
        await using (var rows = await cmd.ExecuteReaderAsync())
            while (await rows.ReadAsync())
            {
                string? S(int i) => rows.IsDBNull(i) ? null : rows.GetString(i);
                loads.Add(rows.GetString(0), (S(1) ?? "", S(2), S(3), S(4), S(5), S(6)));
            }

        var owners = loads.Keys.ToArray();
        List<Stop> stops = [];
        List<Shipment> shipments = [];
        List<TrackingEvent> events = [];
        List<DispatchNote> notes = [];
        if (owners.Length > 0)
        {
            stops = await Children("""
                select id,load_id,sequence,facility_id from stops where load_id=any($1)
                order by sequence,id collate "C" limit 101
                """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.IsDBNull(3) ? "" : r.GetString(3)));
            shipments = await Children("select id,load_id,name from shipments where load_id=any($1) order by id collate \"C\" limit 101",
                owners, r => new Shipment(r.GetString(0), r.GetString(1), r.IsDBNull(2) ? "" : r.GetString(2)));
            events = await Children("select id,load_id,name from tracking_events where load_id=any($1) order by id collate \"C\" limit 101",
                owners, r => new TrackingEvent(r.GetString(0), r.GetString(1), r.IsDBNull(2) ? "" : r.GetString(2)));
            notes = await Children("select id,load_id,name from dispatch_notes where load_id=any($1) order by id collate \"C\" limit 101",
                owners, r => new DispatchNote(r.GetString(0), r.GetString(1), r.IsDBNull(2) ? "" : r.GetString(2)));
        }
        var fac = await Names(facilities, Distinct(stops.Select(s => s.FacilityId)), f => f.Id, f => f.Name, f => f.Id);
        var pref = await Names(preferences, Distinct(loads.Values.Select(v => v.CustomerId)), f => f.Id, f => f.Name, f => f.Id);
        var prof = await Names(profiles, Distinct(loads.Values.Select(v => v.CarrierId)), f => f.Id, f => f.Name, f => f.Id);

        var documents = loads.OrderBy(p => p.Key, StringComparer.Ordinal).Select(p => new Document(
            p.Key, p.Value.Ref, p.Value.Carrier, p.Value.Customer, p.Value.Type,
            p.Value.CustomerId != null ? pref.GetValueOrDefault(p.Value.CustomerId) : null,
            p.Value.CarrierId != null ? prof.GetValueOrDefault(p.Value.CarrierId) : null,
            stops.Where(s => s.LoadId == p.Key).Select(s => new Visit(s.Id, s.Sequence, fac.GetValueOrDefault(s.FacilityId))).ToArray(),
            shipments.Where(s => s.LoadId == p.Key).Select(s => new Item(s.Id, s.Name)).ToArray(),
            events.Where(s => s.LoadId == p.Key).Select(s => new Item(s.Id, s.Name)).ToArray(),
            notes.Where(s => s.LoadId == p.Key).Select(s => new Item(s.Id, s.Name)).ToArray())).ToList();

        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        if (documents.Count > 0)
            await Command("INSERT INTO documents select $1, r, b::jsonb from unnest($2::text[], $3::text[]) as u(r,b)",
                scope, documents.Select(d => d.Id).ToArray(),
                documents.Select(d => JsonSerializer.Serialize(d)).ToArray()).ExecuteNonQueryAsync();
    }
}
