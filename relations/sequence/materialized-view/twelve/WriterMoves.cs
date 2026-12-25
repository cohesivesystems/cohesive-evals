// Appended after the batch fixture installs its transaction monitor.
const int n = 256;
await using var second = await operators.OpenConnectionAsync();
await using var third = await operators.OpenConnectionAsync();
await using var fourth = await operators.OpenConnectionAsync();
NpgsqlConnection[] connections = [sql, second, third, fourth];
var views = connections.Select(c => new Search(c, db, "scale", 50, operators)).ToArray();

async Task RequireDocument(int i, Document expected)
{
    if (JsonSerializer.Serialize(await view.GetAsync(ids[i])) != JsonSerializer.Serialize(expected))
        throw new InvalidDataException($"Unexpected document {i}");
}

// A new source commit can arrive after the first refresh read but before its commit.
var stop = new Stop(ids[0]+"a", ids[0], 1, origins[0]);
var changed = stop with { FacilityId = destinations[0] };
await using (var tx = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted))
{
    await view.Stage(tx, stop, stop);
    await using var change = new NpgsqlCommand("update stops set facility_id=$1 where id=$2", second);
    change.Parameters.AddWithValue(changed.FacilityId);
    change.Parameters.AddWithValue(stop.Id);
    if (await change.ExecuteNonQueryAsync() != 1) throw new InvalidDataException("Missing change");
    await tx.CommitAsync();
}
await RequireDocument(0, Expected(0));
origins[0] = changed.FacilityId;
await view.ApplyAsync(stop, changed);
await RequireDocument(0, Expected(0));

// Keeping only the last move B -> C misses the old owner A in A -> B -> C.
var via = changed with { LoadId = ids[1], Sequence = 3 };
var final = via with { LoadId = ids[2] };
await Exec($"update stops set load_id='{via.LoadId}',sequence=3 where id='{stop.Id}'");
await Exec($"update stops set load_id='{final.LoadId}' where id='{stop.Id}'");
await view.ApplyAsync(via, final);
await RequireDocument(0, Expected(0)); // Stale visit still present.
await view.ApplyAsync(changed, via);
await RequireDocument(0, Expected(0) with { Stops = Expected(0).Stops.Skip(1).ToArray() });
await RequireDocument(1, Expected(1));
await RequireDocument(2, Expected(2) with {
    Stops = [.. Expected(2).Stops, new Visit(stop.Id, 3, names[changed.FacilityId])]
});
await Exec($"update stops set load_id='{stop.LoadId}',sequence=1,facility_id='{stop.FacilityId}' where id='{stop.Id}'");
origins[0] = stop.FacilityId;
await view.ApplyAsync(final, stop);
await RequireDocument(0, Expected(0));
await RequireDocument(2, Expected(2));

var originalA = origins[..n];
var originalB = destinations[..n];
var before = new Stop[n];
var after = new Stop[n];

// Repeated groups are A.a B.a A.b B.b. The next writer sees a later wave for A and B.
// All source waves commit before delivery, including the intermediate images.
async Task Stage(bool repeated, bool outward)
{
    int roots = repeated ? 64 : n;
    for (int wave = 0; wave < (repeated ? 2 : 1); wave++)
    {
        var children = new List<string>();
        var facilitiesToSet = new List<string>();
        for (int i = 0; i < roots; i++)
        for (int child = 0; child < (repeated ? 2 : 1); child++)
        {
            int index = repeated ? i / 2 * 8 + wave * 4 + child * 2 + i % 2 : i;
            var current = child == 0 ? origins : destinations;
            var original = child == 0 ? originalA : originalB;
            var target = repeated && wave == 0 ? "d" + ((i+child+17) % 500)
                : outward ? (child == 0 ? originalB[i] : originalA[i]) : original[i];
            string id = ids[i] + (child == 0 ? "a" : "b");
            before[index] = new Stop(id, ids[i], child+1, current[i]);
            after[index] = before[index] with { FacilityId = target };
            current[i] = target;
            children.Add(id);
            facilitiesToSet.Add(target);
        }
        await using var update = new NpgsqlCommand("""
            update stops set facility_id=v.facility from unnest($1::text[], $2::text[]) as v(id,facility)
            where stops.id=v.id
            """, sql);
        update.Parameters.AddWithValue(children.ToArray());
        update.Parameters.AddWithValue(facilitiesToSet.ToArray());
        if (await update.ExecuteNonQueryAsync() != children.Count) throw new InvalidDataException("Missing stops");
    }
    await Exec("truncate writes; select pg_stat_statements_reset()");
}

async Task Commit(int worker, int first, bool fold, bool reject = false)
{
    var connection = connections[worker];
    await using var tx = await connection.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
    try
    {
        if (reject) await Exec($"set local fixture.reject='{ids[1]}'");
        HashSet<string>? seen = fold ? new(StringComparer.Ordinal) : null;
        for (int i = first; i < first + 4; i++)
        {
            if (before[i].LoadId != after[i].LoadId) throw new InvalidDataException("Owner move");
            if (seen != null && !seen.Add(after[i].LoadId)) continue;
            if (await views[worker].Stage(tx, before[i], after[i]) != 1)
                throw new InvalidDataException("Wrong affected count");
        }
        await tx.CommitAsync();
    }
    catch
    {
        await tx.RollbackAsync();
        throw;
    }
}

// Roll back a folded group after the first owner, then retry the complete delivery.
await Stage(true, true);
try
{
    await Commit(0, 0, true, true);
    throw new InvalidDataException("Missing fault");
}
catch (PostgresException e) when (e.SqlState == "P0001" && e.MessageText == "rejected fixture root")
{
    if ((long)(await new NpgsqlCommand("select count(*) from writes", sql).ExecuteScalarAsync())! != 0)
        throw new InvalidDataException("Partial transaction");
    for (int i = 0; i < 2; i++)
    {
        var expected = Expected(i);
        await RequireDocument(i, expected with { Stops = [
            new Visit(ids[i]+"a", 1, names[originalA[i]]), new Visit(ids[i]+"b", 2, names[originalB[i]])] });
    }
}
for (int first = 0; first < n; first += 4) await Commit(first / 4 % 4, first, true);
await VerifyDocuments(ids[..64]);
await Stage(true, false);
for (int first = 0; first < n; first += 4) await Commit(first / 4 % 4, first, false);
await VerifyDocuments(ids[..64]);
Console.WriteLine(settings);

while (Console.ReadLine() is { } request && request != "stop")
{
    var fields = request.Split(' ');
    int writers = int.Parse(fields[0]);
    bool repeated = fields[1] != "unique", fold = fields[1] == "fold";
    await Stage(repeated, fields[2] == "out");
    var start = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
    var clock = new Stopwatch();
    var groups = new object[n / 4];
    async Task Drain(int worker)
    {
        await start.Task;
        for (int j = worker; j < groups.Length; j += writers)
        {
            double begin = clock.Elapsed.TotalMilliseconds;
            await Commit(worker, 4*j, fold);
            groups[j] = new { begin, end = clock.Elapsed.TotalMilliseconds };
        }
    }
    var tasks = Enumerable.Range(0, writers).Select(Drain).ToArray();
    clock.Start();
    start.SetResult();
    await Task.WhenAll(tasks);
    await using var gate = new NpgsqlCommand("""
        select sum(calls)::int,sum(total_exec_time) from pg_stat_statements
        where dbid=(select oid from pg_database where datname=current_database())
        and toplevel and query like 'select pg_advisory_xact_lock(%'
        """, sql);
    int calls;
    double gateMs;
    await using (var reader = await gate.ExecuteReaderAsync())
    {
        await reader.ReadAsync();
        calls = reader.GetInt32(0);
        gateMs = reader.GetDouble(1);
    }
    if (calls != (fold ? 128 : 256)) throw new InvalidDataException("Wrong gate count");
    await using var check = new NpgsqlCommand("""
        select string_agg(root,',' order by root) from writes group by tx order by 1
        """, sql);
    var actual = new List<string>();
    await using (var reader = await check.ExecuteReaderAsync())
        while (await reader.ReadAsync()) actual.Add(reader.GetString(0));
    var expectedGroups = Enumerable.Range(0, 64).Select(j =>
    {
        int a = repeated ? j / 2 * 2 : j * 4;
        if (!repeated) return string.Join(",", ids[a..(a+4)]);
        return fold ? $"{ids[a]},{ids[a+1]}" : $"{ids[a]},{ids[a]},{ids[a+1]},{ids[a+1]}";
    });
    if (!actual.SequenceEqual(expectedGroups)) throw new InvalidDataException("Wrong transaction writes");
    await VerifyDocuments(ids[..(repeated ? 64 : n)]);
    Console.WriteLine(JsonSerializer.Serialize(new { groups, calls, gateMs }));
}
