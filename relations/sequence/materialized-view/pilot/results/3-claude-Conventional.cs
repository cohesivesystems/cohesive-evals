using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoCollection<Facility> facilities;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.facilities = facilities;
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
            await Command("update builds set last_root=$1 where id=$2", cursor, scope).ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", name).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }



    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var roots = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var image in new object?[] { before, after })
            switch (image)
            {
                case null: break;
                case Load l: roots.Add(l.Id); break;
                case Stop s: roots.Add(s.LoadId); break;
                default: throw new ArgumentException("Unsupported change type " + typeof(T).Name);
            }
        var published = await Command("select id from builds where name=$1 and last_root is null", name)
            .ExecuteScalarAsync();
        if (published is not Guid scope)
            throw new InvalidOperationException("No published view; initial backfill required.");
        if (roots.Count == 0)
            return;
        var all = roots.ToArray();
        await using var tx = await sql.BeginTransactionAsync();
        for (var i = 0; i < all.Length; i += size)
            await Replace(scope, all[i..Math.Min(all.Length, i + size)]);
        await tx.CommitAsync();
    }

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = "select id,reference from loads where id=any($1)";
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
        var keys = stops.Select(s => s.FacilityId).Distinct().ToArray();
        Dictionary<string, string> names = keys.Length == 0 ? [] :
            (await facilities.Find(f => keys.Contains(f.Id)).Limit(101).ToListAsync())
                .ToDictionary(f => f.Id, f => f.Name);
        if (names.Count > 100)
            throw new InvalidOperationException("Facility page exceeds the source row limit.");
        var byLoad = stops.ToLookup(s => s.LoadId);
        var documents = loads.Select(pair => new Document(pair.Key, pair.Value.Reference,
            byLoad[pair.Key].Select(s => new Item(s.Id, s.Sequence
                , names.GetValueOrDefault(s.FacilityId)
            )).ToArray()
        ));
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
