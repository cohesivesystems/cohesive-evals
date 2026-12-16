using System.Text.Json;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

public sealed class Search : ISearch
{
    private const int StopLimit = 100;
    private readonly NpgsqlConnection _sql;
    private readonly string _name;
    private readonly int _size;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        if (size <= 0) throw new ArgumentOutOfRangeException(nameof(size));
        _sql = sql; _name = name; _size = size;
    }

    private static NpgsqlParameter P(object v) => new() { Value = v };
    private static NpgsqlParameter P(NpgsqlDbType t, object v) => new() { NpgsqlDbType = t, Value = v };

    private NpgsqlCommand Cmd(string text, NpgsqlTransaction? tx, params NpgsqlParameter[] ps)
    {
        var c = new NpgsqlCommand(text, _sql, tx);
        foreach (var p in ps) c.Parameters.Add(p);
        return c;
    }

    public async Task InitializeAsync()
    {
        await using var tx = await _sql.BeginTransactionAsync();
        await using (var l = Cmd("SELECT pg_advisory_xact_lock(727401)", tx)) await l.ExecuteNonQueryAsync();
        foreach (var ddl in new[]
        {
            "CREATE TABLE IF NOT EXISTS builds(id uuid primary key, name text, last_root text)",
            "CREATE TABLE IF NOT EXISTS documents(scope uuid references builds(id), root text, body jsonb, primary key(scope,root))",
            "CREATE UNIQUE INDEX IF NOT EXISTS builds_published_name ON builds(name) WHERE last_root IS NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS builds_building_name ON builds(name) WHERE last_root IS NOT NULL",
        })
        {
            await using var c = Cmd(ddl, tx);
            await c.ExecuteNonQueryAsync();
        }
        await tx.CommitAsync();
    }

    public async Task BackfillAsync()
    {
        var build = Guid.NewGuid();
        await using (var tx = await _sql.BeginTransactionAsync())
        {
            // discard any abandoned build for this view
            await using (var c = Cmd("DELETE FROM documents WHERE scope IN (SELECT id FROM builds WHERE name=$1 AND last_root IS NOT NULL)", tx, P(_name))) await c.ExecuteNonQueryAsync();
            await using (var c = Cmd("DELETE FROM builds WHERE name=$1 AND last_root IS NOT NULL", tx, P(_name))) await c.ExecuteNonQueryAsync();
            await using (var c = Cmd("INSERT INTO builds(id,name,last_root) VALUES ($1,$2,'')", tx, P(NpgsqlDbType.Uuid, build), P(_name))) await c.ExecuteNonQueryAsync();
            await tx.CommitAsync();
        }

        var cursor = "";
        while (true)
        {
            var ids = new List<string>();
            await using (var c = Cmd("SELECT id FROM loads WHERE id > $1 ORDER BY id COLLATE \"C\" LIMIT $2", null, P(cursor), P(_size)))
            await using (var r = await c.ExecuteReaderAsync())
                while (await r.ReadAsync()) ids.Add(r.GetString(0));
            if (ids.Count == 0) break;

            var arr = ids.ToArray();
            var loads = new List<(string Id, string Ref)>();
            await using (var c = Cmd("SELECT id, reference FROM loads WHERE id=ANY($1) ORDER BY id COLLATE \"C\"", null, P(NpgsqlDbType.Array | NpgsqlDbType.Text, arr)))
            await using (var r = await c.ExecuteReaderAsync())
                while (await r.ReadAsync()) loads.Add((r.GetString(0), r.IsDBNull(1) ? "" : r.GetString(1)));

            var owners = loads.Select(l => l.Id).ToArray();
            var stops = new List<Stop>();
            if (owners.Length > 0)
            {
                await using var c = Cmd("SELECT id, load_id, sequence, facility_id FROM stops WHERE load_id=ANY($1) ORDER BY load_id COLLATE \"C\", sequence, id COLLATE \"C\" LIMIT $2",
                    null, P(NpgsqlDbType.Array | NpgsqlDbType.Text, owners), P(StopLimit + 1));
                await using var r = await c.ExecuteReaderAsync();
                while (await r.ReadAsync())
                {
                    stops.Add(new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.IsDBNull(3) ? "" : r.GetString(3)));
                    if (stops.Count > StopLimit) throw new InvalidOperationException("source row limit exceeded");
                }
            }

            var byLoad = stops.GroupBy(s => s.LoadId).ToDictionary(g => g.Key,
                g => (IReadOnlyList<Item>)g.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
                    .Select(s => new Item(s.Id, s.Sequence)).ToList());
            var roots = new string[loads.Count];
            var bodies = new string[loads.Count];
            for (var i = 0; i < loads.Count; i++)
            {
                roots[i] = loads[i].Id;
                var doc = new Document(loads[i].Id, loads[i].Ref,
                    byLoad.TryGetValue(loads[i].Id, out var it) ? it : new List<Item>());
                bodies[i] = JsonSerializer.Serialize(doc);
            }

            var last = ids[^1];
            await using (var tx = await _sql.BeginTransactionAsync())
            {
                await using (var c = Cmd("INSERT INTO documents (scope, root, body) SELECT $1, t.r, t.b::jsonb FROM unnest($2::text[], $3::text[]) AS t(r, b)",
                    tx, P(NpgsqlDbType.Uuid, build), P(NpgsqlDbType.Array | NpgsqlDbType.Text, roots), P(NpgsqlDbType.Array | NpgsqlDbType.Text, bodies)))
                    await c.ExecuteNonQueryAsync();
                await using (var c = Cmd("UPDATE builds SET last_root=$1 WHERE id=$2", tx, P(last), P(NpgsqlDbType.Uuid, build)))
                    await c.ExecuteNonQueryAsync();
                await tx.CommitAsync();
            }
            cursor = last;
            if (ids.Count < _size) break;
        }

        await using (var tx = await _sql.BeginTransactionAsync())
        {
            await using (var c = Cmd("DELETE FROM documents WHERE scope IN (SELECT id FROM builds WHERE name=$1 AND last_root IS NULL)", tx, P(_name))) await c.ExecuteNonQueryAsync();
            await using (var c = Cmd("DELETE FROM builds WHERE name=$1 AND last_root IS NULL", tx, P(_name))) await c.ExecuteNonQueryAsync();
            await using (var c = Cmd("UPDATE builds SET last_root=NULL WHERE id=$1", tx, P(NpgsqlDbType.Uuid, build))) await c.ExecuteNonQueryAsync();
            await tx.CommitAsync();
        }
    }

    public async Task<Document?> GetAsync(string id)
    {
        Guid? scope = null;
        await using (var c = Cmd("SELECT id FROM builds WHERE name=$1 AND last_root IS NULL", null, P(_name)))
        await using (var r = await c.ExecuteReaderAsync())
            if (await r.ReadAsync()) scope = r.GetGuid(0);
        if (scope is null) throw new InvalidOperationException("View has not been published");

        string? body = null;
        await using (var c = Cmd("SELECT body::text FROM documents WHERE scope=$1 AND root=$2", null, P(NpgsqlDbType.Uuid, scope.Value), P(id)))
        await using (var r = await c.ExecuteReaderAsync())
            if (await r.ReadAsync()) body = r.GetString(0);
        return body is null ? null : JsonSerializer.Deserialize<Document>(body);
    }
}
