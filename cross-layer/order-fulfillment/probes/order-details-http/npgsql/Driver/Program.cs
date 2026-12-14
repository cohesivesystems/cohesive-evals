using Npgsql;
using NpgsqlTypes;
using System.Diagnostics;
using System.Text.Json;

// The shape run isolates SQL text and parameters. The lifetime run crosses
// command reuse with connection reuse on the exact same generated statement.
bool lifetime = args[2] == "lifetime";
var sql = File.ReadAllText(args[0]);
var shortSql = """
    SELECT o.order_id,o.status,r.reservation_id,i.sku,r.quantity,i.available
    FROM public.cohesive_orders o
    LEFT JOIN public.cohesive_reservations r ON o.order_id COLLATE "C"=r.order_id COLLATE "C"
    LEFT JOIN public.cohesive_inventory i ON r.sku COLLATE "C"=i.sku COLLATE "C"
    WHERE o.order_id=$1 AND o.partition_key=$2 LIMIT 2147483647
    """;
var constants = sql.Replace("$3 AS", "true AS").Replace("$4 AS", "true AS");
var variants = new Dictionary<string, string> {
    ["generated"] = sql,
    [lifetime ? "reused" : "constants"] = lifetime ? sql : constants,
    ["short"] = shortSql,
    ["padded"] = shortSql.PadRight(sql.Length),
    [lifetime ? "open" : "leased"] = sql,
    ["retained"] = sql
};
await using var db = NpgsqlDataSource.Create(Environment.GetEnvironmentVariable("NATIVE")!);
var observations = new List<object>();
var keys = variants.Keys.ToArray();
var clock = (double)Stopwatch.Frequency;
var expected = new Dictionary<string, (string, string, string, int, int)>();
using var cts = new CancellationTokenSource();
var token = cts.Token;
foreach (var name in keys) await Sample(name, 600, false);
var before = await Snapshot();
for (int i = 0; i < 12; i++)
{
    var rotated = keys.Skip(i % keys.Length).Concat(keys.Take(i % keys.Length));
    foreach (var name in i < keys.Length ? rotated.Reverse() : rotated)
        await Sample(name, 300, true);
}
var after = await Snapshot();
File.WriteAllText(args[1], JsonSerializer.Serialize(new { clock, variants, before, after, observations }));

async Task Sample(string name, int count, bool save)
{
    var text = variants[name];
    var samples = new long[count][];
    for (int j = 0; j < count; j++) samples[j] = new long[7];
    await using var held = name is "retained" or "open" ? await db.OpenConnectionAsync() : null;
    await using var kept = name switch
    {
        "reused" => db.CreateCommand(text),
        "retained" => held!.CreateCommand(),
        _ => null
    };
    for (int j = 0; j < count; j++)
    {
        var v = samples[j];
        v[0] = Stopwatch.GetTimestamp();
        var open = name == "leased" ? await db.OpenConnectionAsync(token) : held;
        var command = kept ?? open?.CreateCommand() ?? db.CreateCommand(text);
        if (kept == null || j == 0)
        {
            if (kept != null || open != null) command.CommandText = text;
            command.Parameters.Add(new NpgsqlParameter { NpgsqlDbType = NpgsqlDbType.Text, Value = "small" });
            command.Parameters.Add(new NpgsqlParameter { NpgsqlDbType = NpgsqlDbType.Text, Value = "local" });
            if (text == sql)
            {
                command.Parameters.Add(new NpgsqlParameter { NpgsqlDbType = NpgsqlDbType.Boolean, Value = true });
                command.Parameters.Add(new NpgsqlParameter { NpgsqlDbType = NpgsqlDbType.Boolean, Value = true });
            }
        }
        else if (lifetime)
        {
            command.Parameters[0].Value = "small";
            command.Parameters[1].Value = "local";
            command.Parameters[2].Value = true;
            command.Parameters[3].Value = true;
        }
        // The synchronous interval includes provider work up to Task return.
        // The await interval also includes transport and continuation scheduling.
        v[1] = Stopwatch.GetTimestamp();
        var pending = command.ExecuteReaderAsync(token);
        v[2] = Stopwatch.GetTimestamp();
        var reader = await pending.ConfigureAwait(false);
        v[3] = Stopwatch.GetTimestamp();
        int n = 0;
        while (await reader.ReadAsync(token).ConfigureAwait(false))
        {
            var row = (reader.GetString(0), reader.GetString(1), reader.GetString(3), reader.GetInt32(4), reader.GetInt32(5));
            var key = reader.GetString(2);
            if (!save && name == "generated" && j == 0) expected[key] = row;
            if (!expected.TryGetValue(key, out var prior) || prior != row) throw new Exception("Wrong result");
            n++;
        }
        if (n != 8 || expected.Count != 8) throw new Exception("Unexpected row count");
        v[4] = Stopwatch.GetTimestamp();
        await reader.DisposeAsync();
        if (kept == null) await command.DisposeAsync();
        if (name == "leased") await open!.DisposeAsync();
        if (lifetime && kept != null)
            foreach (NpgsqlParameter slot in kept.Parameters) slot.Value = DBNull.Value;
        v[5] = Stopwatch.GetTimestamp();
        v[6] = n;
    }
    if (save) observations.Add(new { name, samples });
}

async Task<object[]> Snapshot()
{
    var info = new List<object>();
    await using var query = db.CreateCommand(
        "SELECT statement, generic_plans, custom_plans, pg_backend_pid() FROM pg_prepared_statements WHERE NOT from_sql");
    await using var rows = await query.ExecuteReaderAsync();
    while (await rows.ReadAsync())
    {
        var key = variants.FirstOrDefault(x => x.Value == rows.GetString(0)).Key;
        if (key != null)
            info.Add(new { key, generic = rows.GetInt64(1), custom = rows.GetInt64(2), pid = rows.GetInt32(3) });
    }
    if (info.Count != variants.Values.Distinct().Count()) throw new Exception("Unprepared control");
    return info.ToArray();
}
