using System.Data;
using System.Linq.Expressions;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int Cap = 100;
    readonly NpgsqlConnection sql;
    readonly IMongoDatabase db;
    readonly string name;
    readonly int size;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.db = db;
        this.name = name;
        this.size = size;
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    async Task EnsureOpen()
    {
        if (sql.State == ConnectionState.Closed)
            await sql.OpenAsync();
    }

    public async Task InitializeAsync()
    {
        await EnsureOpen();
        await Command("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text, body jsonb not null,
                primary key(scope,root));
            """).ExecuteNonQueryAsync();
    }

    async Task<Guid> Published() =>
        await Command("select id from builds where name=$1 and last_root is null", name)
            .ExecuteScalarAsync() is Guid id ? id
            : throw new InvalidOperationException("No published view; initial backfill required.");

    public async Task<Document?> GetAsync(string id)
    {
        await EnsureOpen();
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
        await EnsureOpen();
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
        await EnsureOpen();
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        var subject = after ?? before;
        switch (subject)
        {
            case Load:
                await Owners(scope, new[] { before, after }.OfType<Load>().Select(x => x.Id));
                break;
            case Stop:
                await Owners(scope, new[] { before, after }.OfType<Stop>().Select(x => x.LoadId));
                break;
            case Shipment:
                await Owners(scope, new[] { before, after }.OfType<Shipment>().Select(x => x.LoadId));
                break;
            case TrackingEvent:
                await Owners(scope, new[] { before, after }.OfType<TrackingEvent>().Select(x => x.LoadId));
                break;
            case DispatchNote:
                await Owners(scope, new[] { before, after }.OfType<DispatchNote>().Select(x => x.LoadId));
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case Carrier c:
                await RefreshOwners(scope, c.Id, ByColumn("carrier_id"));
                break;
            case Profile p:
                await RefreshOwners(scope, p.Id, ByColumn("carrier_id"));
                break;
            case Customer c:
                await RefreshOwners(scope, c.Id, ByColumn("customer_id"));
                break;
            case Preferences p:
                await RefreshOwners(scope, p.Id, ByColumn("customer_id"));
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, ByColumn("equipment_id"));
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    static string ByColumn(string column) =>
        $"select id from loads where {column}=$1 and id>$2 order by id limit $3";

    async Task Owners(Guid scope, IEnumerable<string> owners)
    {
        foreach (var batch in owners.Distinct(StringComparer.Ordinal).Chunk(size))
            await Replace(scope, batch);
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

    async Task<Dictionary<string, string>> Lookup<T>(string collection, IEnumerable<string?> keys,
        Expression<Func<T, string>> id, Func<T, string> value)
    {
        var distinct = keys.Where(k => k != null).Select(k => k!).Distinct(StringComparer.Ordinal).ToArray();
        Dictionary<string, string> result = [];
        if (distinct.Length == 0)
            return result;
        var found = await db.GetCollection<T>(collection)
            .Find(Builders<T>.Filter.In(id, distinct)).Limit(Cap + 1).ToListAsync();
        if (found.Count > Cap)
            throw new InvalidOperationException($"{collection} exceeds the source row limit.");
        var key = id.Compile();
        foreach (var item in found)
            result[key(item)] = value(item);
        return result;
    }

    async Task<List<(string Id, string Owner, string? A, int N)>> Children(string table, string[] ids, bool stops)
    {
        var text = stops
            ? "select id,load_id,facility_id,sequence from stops where load_id=any($1) limit 101"
            : $"select id,load_id,name,0 from {table} where load_id=any($1) limit 101";
        List<(string, string, string?, int)> list = [];
        await using (var query = Command(text, (object)ids))
        await using (var rows = await query.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                list.Add((rows.GetString(0), rows.GetString(1), rows.IsDBNull(2) ? null : rows.GetString(2),
                    rows.IsDBNull(3) ? 0 : rows.GetInt32(3)));
        if (list.Count > Cap)
            throw new InvalidOperationException($"{table} page exceeds the source row limit.");
        return list;
    }

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select l.id,l.reference,c.id,c.name,cu.id,cu.name,et.name
            from loads l
            left join carriers c on c.id=l.carrier_id
            left join customers cu on cu.id=l.customer_id
            left join equipment e on e.id=l.equipment_id
            left join equipment_types et on et.id=e.type_id
            where l.id=any($1)
            """;
        var loads = new Dictionary<string, (string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? Type)>();
        await using (var query = Command(roots, (object)ids))
        await using (var rows = await query.ExecuteReaderAsync())
            while (await rows.ReadAsync())
            {
                string? S(int i) => rows.IsDBNull(i) ? null : rows.GetString(i);
                loads[rows.GetString(0)] = (S(1)!, S(2), S(3), S(4), S(5), S(6));
            }

        List<Document> documents = [];
        if (loads.Count > 0)
        {
            var owners = loads.Keys.ToArray();
            var stops = await Children("stops", owners, true);
            var shipments = await Children("shipments", owners, false);
            var events = await Children("tracking_events", owners, false);
            var notes = await Children("dispatch_notes", owners, false);

            var facilities = await Lookup<Facility>("facilities", stops.Select(s => s.A), f => f.Id, f => f.Name);
            var prefs = await Lookup<Preferences>("preferences", loads.Values.Select(l => l.CustomerId),
                f => f.Id, f => f.Name);
            var profiles = await Lookup<Profile>("profiles", loads.Values.Select(l => l.CarrierId),
                f => f.Id, f => f.Name);

            Item[] Items(List<(string Id, string Owner, string? A, int N)> source, string owner) =>
                source.Where(x => x.Owner == owner).OrderBy(x => x.Id, StringComparer.Ordinal)
                    .Select(x => new Item(x.Id, x.A!)).ToArray();

            foreach (var (id, l) in loads)
                documents.Add(new Document(id, l.Reference, l.Carrier, l.Customer, l.Type,
                    l.CustomerId != null && prefs.TryGetValue(l.CustomerId, out var p) ? p : null,
                    l.CarrierId != null && profiles.TryGetValue(l.CarrierId, out var pr) ? pr : null,
                    stops.Where(s => s.Owner == id)
                        .OrderBy(s => s.N).ThenBy(s => s.Id, StringComparer.Ordinal)
                        .Select(s => new Visit(s.Id, s.N,
                            s.A != null && facilities.TryGetValue(s.A, out var fn) ? fn : null)).ToArray(),
                    Items(shipments, id), Items(events, id), Items(notes, id)));
        }
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        if (documents.Count > 0)
            await Command("""
                INSERT INTO documents SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
