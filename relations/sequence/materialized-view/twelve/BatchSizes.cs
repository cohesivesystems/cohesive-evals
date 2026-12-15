// Shared by the two verified Load Search hosts. All source changes commit before notification delivery.
Console.WriteLine("ready");
if (Console.ReadLine() != "run") throw new InvalidOperationException("Missing barrier");
await view.BackfillAsync();
await Verify(ids);
await Exec("""
    truncate writes;
    alter table writes add column tx bigint default txid_current();
    create or replace function monitor() returns trigger language plpgsql as $$
    begin
        if new.root=current_setting('fixture.reject', true) then
            raise exception 'rejected fixture root';
        end if;
        insert into writes(root) values(new.root);
        return null;
    end $$;
    """);
var settings = (string)(await new NpgsqlCommand(
    "select current_setting('fsync') || '/' || current_setting('synchronous_commit')", sql).ExecuteScalarAsync())!;
if (settings != "on/on") throw new InvalidDataException("Missing durable settings");

async Task<(Stop? Before, Stop? After)[]> Prepare(int length, int perRoot)
{
    var changes = new (Stop? Before, Stop? After)[length];
    var children = new string[length];
    var targets = new string[length];
    for (int i = 0; i < length; i++)
    {
        int root = i / perRoot;
        bool first = i % perRoot == 0;
        var source = first ? origins : destinations;
        children[i] = ids[root] + (first ? "a" : "b");
        var old = new Stop(children[i], ids[root], first ? 1 : 2, source[root]);
        // Rotating 500 ranks by 250 is reversible and preserves the key frequency distribution.
        targets[i] = source[root][..1] + ((int.Parse(source[root].AsSpan(1)) + 250) % 500);
        changes[i] = (old, old with { FacilityId = targets[i] });
        source[root] = targets[i];
    }
    await using var update = new NpgsqlCommand("""
        update stops set facility_id=v.facility from unnest($1::text[], $2::text[]) as v(id,facility)
        where stops.id=v.id
        """, sql);
    update.Parameters.AddWithValue(children);
    update.Parameters.AddWithValue(targets);
    if (await update.ExecuteNonQueryAsync() != length) throw new InvalidDataException("Missing Stop");
    await Exec("truncate writes");
    return changes;
}

async Task Check(int roots, int groupSize)
{
    await Verify(ids[..roots]);
    await using var cmd = new NpgsqlCommand("select tx from writes order by root", sql);
    await using var reader = await cmd.ExecuteReaderAsync();
    var seen = new HashSet<long>();
    long tx = 0;
    for (int i = 0; i < roots; i++)
    {
        if (!await reader.ReadAsync()) throw new InvalidDataException("Missing write");
        long actual = reader.GetInt64(0);
        if (i % groupSize == 0)
        {
            if (!seen.Add(actual)) throw new InvalidDataException("Merged transactions");
            tx = actual;
        }
        if (actual != tx) throw new InvalidDataException("Split transaction");
    }
}

// Fail after the first 50-root page. Verify rollback and warm both paths on retry.
var originals = ids[..64].Select((_, i) => JsonSerializer.Serialize(Expected(i))).ToArray();
var warm = await Prepare(64, 1);
await Exec($"set fixture.reject='{ids[63]}'");
try
{
    await view.ApplyBatchAsync<Stop>(warm);
    throw new InvalidDataException("Missing fault");
}
catch (PostgresException e) when (e.SqlState == "P0001" && e.MessageText == "rejected fixture root")
{
    if ((long)(await new NpgsqlCommand("select count(*) from writes", sql).ExecuteScalarAsync())! != 0)
        throw new InvalidDataException("Partial write");
    for (int i = 0; i < 64; i++)
        if (JsonSerializer.Serialize(await view.GetAsync(ids[i])) != originals[i])
            throw new InvalidDataException("Rollback failed");
}
await Exec("reset fixture.reject");
await view.ApplyBatchAsync<Stop>(warm);
await Check(64, 64);
await view.ApplyBatchAsync<Stop>(await Prepare(64, 1));
await Check(64, 64);
Console.WriteLine(settings);

while (Console.ReadLine() is { } request && request != "stop")
{
    var fields = request.Split(' ');
    int batch = int.Parse(fields[0]), perRoot = int.Parse(fields[1]);
    int rate = int.Parse(fields[2]), length = int.Parse(fields[3]);
    var changes = await Prepare(length, perRoot);
    var starts = new double[length / batch];
    var finishes = new double[starts.Length];
    long bytes = GC.GetTotalAllocatedBytes(true);
    var timer = Stopwatch.StartNew();
    for (int j = 0; j < starts.Length; j++)
    {
        int first = j * batch;
        double due = rate == 0 ? 0 : (first + batch - 1) * 1000d / rate;
        while (timer.Elapsed.TotalMilliseconds < due) await Task.Delay(1);
        starts[j] = timer.Elapsed.TotalMilliseconds;
        long affected = await view.ApplyBatchAsync<Stop>(changes[first..(first + batch)]);
        finishes[j] = timer.Elapsed.TotalMilliseconds;
        if (affected != batch / perRoot) throw new InvalidDataException("Unexpected affected count");
    }
    long allocated = GC.GetTotalAllocatedBytes(true) - bytes;
    await Check(length / perRoot, batch / perRoot);
    Console.WriteLine(JsonSerializer.Serialize(new { starts, finishes, allocated }));
}
