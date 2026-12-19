// Appended after the 100K-load fixture and independent document verifier.
Console.WriteLine("ready");
if (Console.ReadLine() != "run") throw new InvalidOperationException("Missing barrier");
await view.BackfillAsync();
await Verify(ids);
await Exec("""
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
if (settings != "on/on") throw new InvalidDataException("Missing durable commit settings");
const int n = 256;
var keys = ids[..n];
var original = origins[..n];
var alternate = original.Select(x => x == sizes[0].id ? sizes[1].id : sizes[0].id).ToArray();
var before = new Stop[n];
var after = new Stop[n];

async Task Stage(string[] targets)
{
    // Source writes are durable before delivery. No two changes share an owner within a stream.
    for (int i = 0; i < n; i++)
    {
        before[i] = new Stop(keys[i]+"a", keys[i], 1, origins[i]);
        after[i] = before[i] with { FacilityId = targets[i] };
    }
    await using var update = new NpgsqlCommand("""
        update stops set facility_id=v.facility from unnest($1::text[], $2::text[]) as v(root,facility)
        where stops.id=v.root||'a'
        """, sql);
    update.Parameters.AddWithValue(keys);
    update.Parameters.AddWithValue(targets);
    if (await update.ExecuteNonQueryAsync() != n) throw new InvalidDataException("Missing source rows");
    await Exec("truncate writes");
}

async Task Commit(int first, int end, bool reject = false)
{
    await using var tx = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
    try
    {
        if (reject) await Exec($"set local fixture.reject='{keys[end-1]}'");
        for (int i = first; i < end; i++)
            if (await view.Stage(tx, before[i], after[i]) != 1)
                throw new InvalidDataException("Wrong owner count");
        await tx.CommitAsync();
    }
    catch
    {
        await tx.RollbackAsync();
        throw;
    }
}

async Task CheckGroups(List<int> ends)
{
    await using var cmd = new NpgsqlCommand("select root,tx from writes order by root", sql);
    await using var reader = await cmd.ExecuteReaderAsync();
    var seen = new HashSet<long>();
    int i = 0;
    foreach (int end in ends)
    {
        long? tx = null;
        for (; i < end; i++)
        {
            if (!await reader.ReadAsync() || reader.GetString(0) != keys[i])
                throw new InvalidDataException("Unexpected committed root");
            tx ??= reader.GetInt64(1);
            if (tx != reader.GetInt64(1)) throw new InvalidDataException("Split transaction");
        }
        if (!seen.Add(tx!.Value)) throw new InvalidDataException("Merged transactions");
    }
    if (await reader.ReadAsync()) throw new InvalidDataException("Extra writes");
}

// Fail on the eighth write, verify the original documents and retry the same images.
await Stage(alternate);
try
{
    await Commit(0, 8, true);
    throw new InvalidDataException("Fault did not fire");
}
catch (PostgresException e) when (e.SqlState == "P0001" && e.MessageText == "rejected fixture root")
{
    await CheckGroups([]);
    for (int i = 0; i < 8; i++)
        if (JsonSerializer.Serialize(await view.GetAsync(keys[i])) != JsonSerializer.Serialize(Expected(i)))
            throw new InvalidDataException("Partial publication");
}
await Commit(0, 8);
await CheckGroups([8]);
Array.Copy(alternate, origins, 8);
await Verify(keys[..8]);
for (int i = 8; i < n; i += 4) await Commit(i, i+4);
Array.Copy(alternate, origins, n);
await Verify(keys);
// Bring all owners back to the original state and warm the update path.
await Stage(original);
for (int i = 0; i < n; i += 4) await Commit(i, i+4);
Array.Copy(original, origins, n);
await Verify(keys);
Console.WriteLine(settings);

while (Console.ReadLine() is { } request && request != "stop")
{
    var fields = request.Split(' ');
    int cap = int.Parse(fields[0]), wait = int.Parse(fields[1]);
    int burst = int.Parse(fields[2]), period = int.Parse(fields[3]);
    var targets = fields[4] == "out" ? alternate : original;
    await Stage(targets);
    var arrivals = Enumerable.Range(0, n).Select(i => i / burst * period).ToArray();
    var ends = new List<int>(n);
    var groups = new List<object>(n);
    var clock = Stopwatch.StartNew();
    for (int i = 0; i < n;)
    {
        int limit = Math.Min(i + cap, n);
        int due = Math.Min(arrivals[i] + wait, arrivals[limit - 1]);
        // Arrival times are fixed independently of service. Wake-up delays count as queueing.
        while (clock.Elapsed.TotalMilliseconds < due) await Task.Delay(1);
        double start = clock.Elapsed.TotalMilliseconds;
        int end = i + 1;
        while (end < limit && arrivals[end] <= start) end++;
        await Commit(i, end);
        double finish = clock.Elapsed.TotalMilliseconds;
        ends.Add(end);
        groups.Add(new { end, start, finish });
        i = end;
    }
    Array.Copy(targets, origins, n);
    await CheckGroups(ends);
    await Verify(keys);
    Console.WriteLine(JsonSerializer.Serialize(groups));
}
