using System.Text.Json;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

public sealed class Search : ISearch
{
    private const int StopCap = 100;
    private readonly NpgsqlConnection _sql;
    private readonly string _name;
    private readonly int _size;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        if (size <= 0) throw new ArgumentOutOfRangeException(nameof(size));
        _sql = sql;
        _name = name;
        _size = size;
    }

    private async Task ExecAsync(string text)
    {
        await using var c = new NpgsqlCommand(text, _sql);
        await c.ExecuteNonQueryAsync();
    }

    public async Task InitializeAsync()
    {
        await ExecAsync("CREATE TABLE IF NOT EXISTS builds(id uuid PRIMARY KEY, name text, last_root text)");
        await ExecAsync("CREATE TABLE IF NOT EXISTS documents(scope uuid REFERENCES builds(id), root text, body jsonb, PRIMARY KEY(scope, root))");
        await ExecAsync("CREATE INDEX IF NOT EXISTS builds_name_idx ON builds(name)");
        await ExecAsync("CREATE UNIQUE INDEX IF NOT EXISTS builds_published_name_idx ON builds(name) WHERE last_root IS NULL");
    }

    public async Task BackfillAsync()
    {
        var build = Guid.NewGuid();

        // Remove abandoned unpublished builds of this view, then register the new one.
        await using (var tx = await _sql.BeginTransactionAsync())
        {
            await using (var c = new NpgsqlCommand(
                "DELETE FROM documents WHERE scope IN (SELECT id FROM builds WHERE name = $1 AND last_root IS NOT NULL)", _sql, tx))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = _name });
                await c.ExecuteNonQueryAsync();
            }
            await using (var c = new NpgsqlCommand(
                "DELETE FROM builds WHERE name = $1 AND last_root IS NOT NULL", _sql, tx))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = _name });
                await c.ExecuteNonQueryAsync();
            }
            await using (var c = new NpgsqlCommand(
                "INSERT INTO builds(id, name, last_root) VALUES ($1, $2, '')", _sql, tx))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = build });
                c.Parameters.Add(new NpgsqlParameter { Value = _name });
                await c.ExecuteNonQueryAsync();
            }
            await tx.CommitAsync();
        }

        var cursor = "";
        while (true)
        {
            var keys = new List<string>();
            await using (var c = new NpgsqlCommand(
                "SELECT id FROM loads WHERE id > $1 ORDER BY id COLLATE \"C\" LIMIT $2", _sql))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = cursor });
                c.Parameters.Add(new NpgsqlParameter { Value = _size });
                await using var r = await c.ExecuteReaderAsync();
                while (await r.ReadAsync()) keys.Add(r.GetString(0));
            }
            if (keys.Count == 0) break;

            var loads = new List<(string Id, string Reference)>();
            await using (var c = new NpgsqlCommand(
                "SELECT id, reference FROM loads WHERE id = ANY($1) ORDER BY id COLLATE \"C\"", _sql))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = keys.ToArray() });
                await using var r = await c.ExecuteReaderAsync();
                while (await r.ReadAsync()) loads.Add((r.GetString(0), r.IsDBNull(1) ? "" : r.GetString(1)));
            }

            var owners = loads.Select(l => l.Id).ToArray();
            var stops = new Dictionary<string, List<Stop>>(StringComparer.Ordinal);
            if (owners.Length > 0)
            {
                int n = 0;
                await using var c = new NpgsqlCommand(
                    "SELECT id, load_id, sequence, facility_id FROM stops WHERE load_id = ANY($1) " +
                    "ORDER BY load_id COLLATE \"C\", sequence, id COLLATE \"C\" LIMIT $2", _sql);
                c.Parameters.Add(new NpgsqlParameter { Value = owners });
                c.Parameters.Add(new NpgsqlParameter { Value = StopCap + 1 });
                await using var r = await c.ExecuteReaderAsync();
                while (await r.ReadAsync())
                {
                    if (++n > StopCap) throw new InvalidOperationException("source row limit exceeded");
                    var s = new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.IsDBNull(3) ? "" : r.GetString(3));
                    if (!stops.TryGetValue(s.LoadId, out var list)) stops[s.LoadId] = list = new();
                    list.Add(s);
                }
            }

            var roots = new string[loads.Count];
            var bodies = new string[loads.Count];
            for (int i = 0; i < loads.Count; i++)
            {
                var items = stops.TryGetValue(loads[i].Id, out var l)
                    ? l.Select(s => new Item(s.Id, s.Sequence)).ToList()
                    : new List<Item>();
                roots[i] = loads[i].Id;
                bodies[i] = JsonSerializer.Serialize(new Document(loads[i].Id, loads[i].Reference, items));
            }

            cursor = keys[^1];
            await using (var tx = await _sql.BeginTransactionAsync())
            {
                await using (var c = new NpgsqlCommand(
                    "INSERT INTO documents (scope, root, body) SELECT $1, t.r, t.b::jsonb FROM unnest($2::text[], $3::text[]) AS t(r, b)", _sql, tx))
                {
                    c.Parameters.Add(new NpgsqlParameter { Value = build });
                    c.Parameters.Add(new NpgsqlParameter { Value = roots });
                    c.Parameters.Add(new NpgsqlParameter { Value = bodies });
                    await c.ExecuteNonQueryAsync();
                }
                await using (var c = new NpgsqlCommand("UPDATE builds SET last_root = $1 WHERE id = $2", _sql, tx))
                {
                    c.Parameters.Add(new NpgsqlParameter { Value = cursor });
                    c.Parameters.Add(new NpgsqlParameter { Value = build });
                    await c.ExecuteNonQueryAsync();
                }
                await tx.CommitAsync();
            }

            if (keys.Count < _size) break;
        }

        await using (var tx = await _sql.BeginTransactionAsync())
        {
            await using (var c = new NpgsqlCommand(
                "DELETE FROM documents WHERE scope IN (SELECT id FROM builds WHERE name = $1 AND last_root IS NULL)", _sql, tx))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = _name });
                await c.ExecuteNonQueryAsync();
            }
            await using (var c = new NpgsqlCommand("DELETE FROM builds WHERE name = $1 AND last_root IS NULL", _sql, tx))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = _name });
                await c.ExecuteNonQueryAsync();
            }
            await using (var c = new NpgsqlCommand("UPDATE builds SET last_root = NULL WHERE id = $1", _sql, tx))
            {
                c.Parameters.Add(new NpgsqlParameter { Value = build });
                await c.ExecuteNonQueryAsync();
            }
            await tx.CommitAsync();
        }
    }

    public async Task<Document?> GetAsync(string id)
    {
        Guid? build = null;
        await using (var c = new NpgsqlCommand("SELECT id FROM builds WHERE name = $1 AND last_root IS NULL", _sql))
        {
            c.Parameters.Add(new NpgsqlParameter { Value = _name });
            var o = await c.ExecuteScalarAsync();
            if (o is Guid g) build = g;
        }
        if (build is null) throw new InvalidOperationException("view has not been published");

        await using var q = new NpgsqlCommand("SELECT body::text FROM documents WHERE scope = $1 AND root = $2", _sql);
        q.Parameters.Add(new NpgsqlParameter { Value = build.Value });
        q.Parameters.Add(new NpgsqlParameter { Value = id });
        var body = await q.ExecuteScalarAsync() as string;
        return body is null ? null : JsonSerializer.Deserialize<Document>(body);
    }
}
