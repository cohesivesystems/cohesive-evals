using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
#if FACILITIES
    readonly IMongoCollection<Facility> facilities;
#endif

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
#if FACILITIES
        this.facilities = facilities;
#endif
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
#if RECOVERY
            await Command("update builds set last_root=$2 where id=$1", scope, cursor).ExecuteNonQueryAsync();
#endif
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", name).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

#if CHANGES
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
                var owners = new[] { before, after }.OfType<Stop>().Select(s => s.LoadId).Distinct();
                foreach (var batch in owners.Chunk(size))
                    await Replace(scope, batch);
                break;
#if FANOUT
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
#endif
#if CARRIERS
            case Carrier c:
                await RefreshOwners(scope, c.Id,
                    "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
                break;
#endif
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }
#endif

#if FANOUT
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
#endif

    async Task Replace(Guid scope, string[] ids)
    {
#if CARRIERS
        const string roots = """
            select l.id,l.reference,c.name from loads l left join carriers c on c.id=l.carrier_id
            where l.id=any($1)
            """;
#else
        const string roots = "select id,reference from loads where id=any($1)";
#endif
        var loads = new Dictionary<string, (string Reference, string? Carrier)>();
        await using (var rows = await Command(roots, (object)ids).ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(rows.GetString(0), (rows.GetString(1), rows.FieldCount > 2 ? rows[2] as string : null));

        List<Stop> stops = [];
        if (loads.Count > 0)
        {
            await using var query = Command("""
                select id,load_id,sequence,facility_id from stops where load_id=any($1)
                order by sequence,id limit 101
                """, (object)loads.Keys.ToArray());
            await using var rows = await query.ExecuteReaderAsync();
            while (await rows.ReadAsync())
                stops.Add(new(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
            if (stops.Count > 100)
                throw new InvalidOperationException("Stop page exceeds the source row limit.");
        }
#if FACILITIES
        var keys = stops.Select(s => s.FacilityId).Distinct().ToArray();
        Dictionary<string, string> names = keys.Length == 0 ? [] :
            (await facilities.Find(f => keys.Contains(f.Id)).Limit(101).ToListAsync())
                .ToDictionary(f => f.Id, f => f.Name);
#endif
        var byLoad = stops.ToLookup(s => s.LoadId);
        var documents = loads.Select(pair => new Document(pair.Key, pair.Value.Reference,
            byLoad[pair.Key].Select(s => new Item(s.Id, s.Sequence
#if FACILITIES
                , names.GetValueOrDefault(s.FacilityId)
#endif
            )).ToArray()
#if CARRIERS
            , pair.Value.Carrier
#endif
        ));
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
