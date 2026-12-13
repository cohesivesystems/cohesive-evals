using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private const int StopLimit = 100;
    private readonly NpgsqlConnection _sql;
    private readonly string _name;
    private readonly int _size;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        _sql = sql;
        _name = name;
        _size = size;
    }

    private static NpgsqlParameter P(object? v) => new() { Value = v };

    private async Task ExecAsync(string text, params object?[] args)
    {
        await using var cmd = new NpgsqlCommand(text, _sql);
        foreach (var a in args) cmd.Parameters.Add(P(a));
        await cmd.ExecuteNonQueryAsync();
    }

    public async Task InitializeAsync()
    {
        await ExecAsync("CREATE TABLE IF NOT EXISTS builds (id uuid PRIMARY KEY, name text, last_root text)");
        await ExecAsync("CREATE TABLE IF NOT EXISTS documents (scope uuid REFERENCES builds(id), root text, body jsonb, PRIMARY KEY (scope, root))");
        await ExecAsync("CREATE UNIQUE INDEX IF NOT EXISTS builds_published_name ON builds (name) WHERE last_root IS NULL");
        await ExecAsync("CREATE INDEX IF NOT EXISTS builds_name ON builds (name)");
    }

    private async Task DeleteBuildsAsync(string where, params object?[] args)
    {
        await ExecAsync($"DELETE FROM documents WHERE scope IN (SELECT id FROM builds WHERE {where})", args);
        await ExecAsync($"DELETE FROM builds WHERE {where}", args);
    }

    public async Task BackfillAsync()
    {
        // discard leftovers of failed earlier builds
        await using (var tx = await _sql.BeginTransactionAsync())
        {
            await DeleteBuildsAsync("name = $1 AND last_root IS NOT NULL", _name);
            await tx.CommitAsync();
        }

        var build = Guid.NewGuid();
        await ExecAsync("INSERT INTO builds (id, name, last_root) VALUES ($1, $2, '')", build, _name);

        var cursor = "";
        while (true)
        {
            var keys = new List<string>();
            await using (var cmd = new NpgsqlCommand("SELECT id FROM loads WHERE id > $1 ORDER BY id LIMIT $2", _sql))
            {
                cmd.Parameters.Add(P(cursor));
                cmd.Parameters.Add(P(_size));
                await using var r = await cmd.ExecuteReaderAsync();
                while (await r.ReadAsync()) keys.Add(r.GetString(0));
            }
            if (keys.Count == 0) break;
            var arr = keys.ToArray();

            var refs = new Dictionary<string, string>();
            await using (var cmd = new NpgsqlCommand("SELECT id, reference FROM loads WHERE id = ANY($1)", _sql))
            {
                cmd.Parameters.Add(P(arr));
                await using var r = await cmd.ExecuteReaderAsync();
                while (await r.ReadAsync()) refs[r.GetString(0)] = r.IsDBNull(1) ? "" : r.GetString(1);
            }
            var existing = keys.Where(refs.ContainsKey).ToArray();

            var stops = new Dictionary<string, List<Item>>();
            var count = 0;
            await using (var cmd = new NpgsqlCommand(
                "SELECT id, load_id, sequence FROM stops WHERE load_id = ANY($1) ORDER BY load_id, sequence, id LIMIT $2", _sql))
            {
                cmd.Parameters.Add(P(existing));
                cmd.Parameters.Add(P(StopLimit + 1));
                await using var r = await cmd.ExecuteReaderAsync();
                while (await r.ReadAsync())
                {
                    if (++count > StopLimit)
                        throw new InvalidOperationException("source row limit exceeded");
                    var lid = r.GetString(1);
                    if (!stops.TryGetValue(lid, out var l)) stops[lid] = l = new();
                    l.Add(new Item(r.GetString(0), r.GetInt32(2)));
                }
            }

            var roots = existing;
            var bodies = existing.Select(id => JsonSerializer.Serialize(
                new Document(id, refs[id], stops.TryGetValue(id, out var l) ? l : new List<Item>()))).ToArray();
            var last = keys[^1];

            await using (var tx = await _sql.BeginTransactionAsync())
            {
                await using (var cmd = new NpgsqlCommand(
                    "INSERT INTO documents (scope, root, body) SELECT $1, t.r, t.b::jsonb FROM unnest($2::text[], $3::text[]) AS t(r, b)", _sql, tx))
                {
                    cmd.Parameters.Add(P(build));
                    cmd.Parameters.Add(P(roots));
                    cmd.Parameters.Add(P(bodies));
                    await cmd.ExecuteNonQueryAsync();
                }
                await using (var cmd = new NpgsqlCommand("UPDATE builds SET last_root = $1 WHERE id = $2", _sql, tx))
                {
                    cmd.Parameters.Add(P(last));
                    cmd.Parameters.Add(P(build));
                    await cmd.ExecuteNonQueryAsync();
                }
                await tx.CommitAsync();
            }

            cursor = last;
            if (keys.Count < _size) break;
        }

        await using (var tx = await _sql.BeginTransactionAsync())
        {
            await DeleteBuildsAsync("name = $1 AND last_root IS NULL", _name);
            await ExecAsync("UPDATE builds SET last_root = NULL WHERE id = $1", build);
            await tx.CommitAsync();
        }
    }

    public async Task<Document?> GetAsync(string id)
    {
        Guid? scope = null;
        await using (var cmd = new NpgsqlCommand("SELECT id FROM builds WHERE name = $1 AND last_root IS NULL", _sql))
        {
            cmd.Parameters.Add(P(_name));
            var o = await cmd.ExecuteScalarAsync();
            if (o is Guid g) scope = g;
        }
        if (scope is null) throw new InvalidOperationException("Search view has not been published");
        await using var c2 = new NpgsqlCommand("SELECT body::text FROM documents WHERE scope = $1 AND root = $2", _sql);
        c2.Parameters.Add(P(scope.Value));
        c2.Parameters.Add(P(id));
        var body = await c2.ExecuteScalarAsync() as string;
        return body is null ? null : JsonSerializer.Deserialize<Document>(body);
    }
}
