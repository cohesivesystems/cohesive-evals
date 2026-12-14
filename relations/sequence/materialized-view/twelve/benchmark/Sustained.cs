using System.Diagnostics;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

// Keep one published view across warmup and all eight measured cycles.
sealed class Sustained(NpgsqlConnection sql, IMongoCollection<Facility> facilities, ISearch view, int loads)
{
    sealed class Mismatch(string message) : Exception(message);
    readonly Dictionary<string,string> names = new() { ["single"]="S", ["group"]="G", ["other"]="O" };
    readonly HashSet<int> moved = [];
    readonly List<(string Mode, double Ms, int Writes)> timings = [];

    public async Task Run()
    {
        try
        {
            await facilities.InsertManyAsync(Enumerable.Range(1, 80).Select(i => new Facility($"alt-{i:D4}", $"Alt {i}")));
            await Rebuild();
            await Cycle(0);
            await using var analyze = new NpgsqlCommand("analyze", sql);
            await analyze.ExecuteNonQueryAsync();
            var initial = await Snapshot();
            List<object> samples = [];
            for (int cycle = 1; cycle <= 8; cycle++)
            {
                timings.Clear();
                await Cycle(cycle);
                foreach (var batch in timings.GroupBy(t => t.Mode))
                    samples.Add(new { cycle, mode = batch.Key, operations = batch.Count(),
                        writes = batch.Sum(t => t.Writes), ms = batch.Sum(t => t.Ms) });
            }
            var final = await Snapshot();
            await CheckAll();
            await Rebuild();
            await CheckAll();
            Console.WriteLine(JsonSerializer.Serialize(new { initial, final, samples, verified = loads }));
        }
        catch (Mismatch failure)
        {
            Console.WriteLine(JsonSerializer.Serialize(new { failed = failure.Message }));
        }
    }

    async Task<object> Snapshot()
    {
        var query = """
            select relname, reltuples::bigint, pg_total_relation_size(oid)
            from pg_class where relnamespace='public'::regnamespace and relkind='r'
            """;
        Dictionary<string,object> tables = [];
        await using (var command = new NpgsqlCommand(query, sql))
        await using (var reader = await command.ExecuteReaderAsync())
            while (await reader.ReadAsync())
                tables.Add(reader.GetString(0), new { estimate = reader.GetInt64(1), bytes = reader.GetInt64(2) });
#if COHESIVE
        await using var counts = new NpgsqlCommand("""
            select count(*), sum(case when to_jsonb(d) ? 'keys' then jsonb_array_length(to_jsonb(d)->'keys') else 1 end)
            from cohesive_root_dependencies d
            """, sql);
        await using var rows = await counts.ExecuteReaderAsync();
        await rows.ReadAsync();
        return new { tables, rows = rows.GetInt64(0), memberships = rows.GetInt64(1) };
#else
        return new { tables };
#endif
    }

    async Task Rebuild()
    {
        await view.BackfillAsync();
        await CheckWrites("rebuild", Enumerable.Range(1, loads));
    }

    async Task Cycle(int cycle)
    {
        // Rotate four cohorts. Each stop changes facility twice during measurement.
        foreach (int i in Enumerable.Range(1 + cycle % 4 * 20, 20))
        {
            var id = $"{i:D4}";
            var original = $"extra-{id}-3";
            var alternative = $"alt-{id}";
            names.TryAdd(original, $"Extra {i}/3");
            names.TryAdd(alternative, $"Alt {i}");
            bool outbound = moved.Add(i);
            if (!outbound) moved.Remove(i);
            Stop before = new(id+"-3", id, 3, outbound ? original : alternative);
            var after = before with { FacilityId = outbound ? alternative : original };
            await using var update = new NpgsqlCommand("update stops set facility_id=$1 where id=$2 and facility_id=$3", sql);
            update.Parameters.AddWithValue(after.FacilityId);
            update.Parameters.AddWithValue(before.Id);
            update.Parameters.AddWithValue(before.FacilityId);
            if (await update.ExecuteNonQueryAsync() != 1) throw new InvalidOperationException("Bad stop fixture");
            await Measure("move", before, after, [i]);
            await Rename("vacated", before.FacilityId, []);
            await Rename("current", after.FacilityId, [i]);
        }
        await Rename("single", "single", [1]);
        await Rename("group", "group", Enumerable.Range(1, 64));
        await Rename("other", "other", Enumerable.Range(2, loads - 1));
    }

    async Task Rename(string mode, string key, IEnumerable<int> owners)
    {
        Facility before = new(key, names[key]);
        var after = before with { Name = before.Name + "!" };
        var result = await facilities.ReplaceOneAsync(f => f.Id == key && f.Name == before.Name, after);
        if (result.ModifiedCount != 1) throw new InvalidOperationException("Bad facility fixture");
        names[key] = after.Name;
        await Measure(mode, before, after, owners);
    }

    async Task Measure<T>(string mode, T before, T after, IEnumerable<int> owners) where T : class
    {
        var start = Stopwatch.GetTimestamp();
        await view.ApplyAsync(before, after);
        var elapsed = Stopwatch.GetElapsedTime(start);
        int count = await CheckWrites(mode, owners);
        timings.Add((mode, elapsed.TotalMilliseconds, count));
        if (count > 0) await Check(owners.First());
    }

    async Task<int> CheckWrites(string mode, IEnumerable<int> owners)
    {
        await using var command = new NpgsqlCommand("""
            with changes as (delete from writes returning root)
            select coalesce(array_agg(root order by root),array[]::text[]) from changes
            """, sql);
        var written = (string[])(await command.ExecuteScalarAsync())!;
        if (!written.SequenceEqual(owners.Select(i => $"{i:D4}")))
            throw new Mismatch($"Unexpected writes for {mode} ({written.Length})");
        return written.Length;
    }

    async Task CheckAll()
    {
        for (int i = 1; i <= loads; i++) await Check(i);
    }

    async Task Check(int i)
    {
        var id = $"{i:D4}";
        Item[] items = [new(id+"a","a"), new(id+"b","b")];
        var key = moved.Contains(i) ? $"alt-{id}" : $"extra-{id}-3";
        var expected = new Document(id,"Ref","Rail","Retail","Box","Morning","Trusted",
            [new(id+"a",1,names[i <= 64 ? "group" : "other"]), new(id+"b",2,names[i == 1 ? "single" : "other"]),
             new(id+"-3",3,names.GetValueOrDefault(key, $"Extra {i}/3")),
             new(id+"-4",4,$"Extra {i}/4"), new(id+"-5",5,$"Extra {i}/5")], items, items, items);
        if (JsonSerializer.Serialize(expected) != JsonSerializer.Serialize(await view.GetAsync(id)))
            throw new Mismatch($"Document mismatch {id}");
    }
}
