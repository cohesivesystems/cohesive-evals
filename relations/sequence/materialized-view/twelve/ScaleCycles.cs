// Appended to the staged Scale.cs fixture after the shared document verifier.
var probe = new GenerationProbe(sql, false);
var small = sizes[0].id;
var middle = sizes[sizes.Length / 2].id;
var busy = sizes[^1].id;
var movers = Enumerable.Range(0, count).Where(i => origins[i] == small).ToArray();
var results = new List<object>();

async Task Measure(string mode, string[] expected, Func<Task> operation)
{
    bool rebuild = mode == "rebuild";
    if (rebuild) await probe.Begin();
    await Exec("truncate writes; select pg_stat_statements_reset()");
    PageLatency.Begin();
    var timer = Stopwatch.StartNew();
    await operation();
    timer.Stop();
    var timing = PageLatency.Snapshot();
    object trace = rebuild ? await probe.End() : new { costs = await RebuildCosts.Read(sql) };
    await Verify(expected);
    results.Add(new { mode, roots = expected.Length, ms = timer.Elapsed.TotalMilliseconds, timing, trace });
}

async Task Rename(string mode, string key)
{
    var before = new Facility(key, names[key]);
    var after = new Facility(key, names[key] += "!");
    await facilities.ReplaceOneAsync(f => f.Id == key, after);
    var expected = ids.Where((_, i) => origins[i] == key).ToArray();
    await Measure(mode, expected, () => view.ApplyAsync(before, after));
}

async Task Move(int i, string target)
{
    var before = new Stop(ids[i]+"a", ids[i], 1, origins[i]);
    var after = before with { FacilityId = target };
    await using var command = new NpgsqlCommand("update stops set facility_id=$1 where id=$2", sql);
    command.Parameters.AddWithValue(target);
    command.Parameters.AddWithValue(before.Id);
    if (await command.ExecuteNonQueryAsync() != 1) throw new InvalidDataException("Missing stop");
    origins[i] = target;
    await Measure("move", [ids[i]], () => view.ApplyAsync(before, after));
}

Console.WriteLine("ready");
for (int step = 0; step < builds + cycles; step++)
{
    if (Console.ReadLine() != "run") throw new InvalidOperationException("Missing run barrier");
    results.Clear();
    if (step < builds)
        await Measure("rebuild", ids, view.BackfillAsync);
    else
    {
        int i = movers[(step - builds) % movers.Length];
        await Move(i, middle);
        await Rename("vacated", small);
        await Rename("joined", middle);
        await Move(i, small);
        await Rename("restored", small);
        await Rename("middle", middle);
        await Rename("busy", busy);
    }
    Console.WriteLine(JsonSerializer.Serialize(results));
}
