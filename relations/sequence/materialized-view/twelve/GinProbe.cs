using System.Diagnostics;
using Npgsql;

// Compiled only into a disposable benchmark. Capture the SDK statement before
// the normal per-operation statistics reset, then replay its bound parameters.
sealed class GinProbe(NpgsqlConnection sql)
{
    string lookup = "";
    const string Index = "cohesive_root_dependencies_by_key";

    public async Task Prepare(bool buffered)
    {
        await using var query = new NpgsqlCommand("""
            -- Restore both literals normalized by pg_stat_statements, the colon and array subscript.
            select replace(replace(query, '$6', ''':'''), '$7', '1')
            from pg_stat_statements
            where dbid=(select oid from pg_database where datname=current_database())
              and query like 'select root from %cohesive_root_dependencies%keys @>%'
            """, sql);
        lookup = (string?)await query.ExecuteScalarAsync()
            ?? throw new InvalidOperationException("Missing single-key SDK statement");
        // Both arms start from an immediate, warmed index. Keep background
        // vacuum from cleaning the list between publication and observation.
        await new NpgsqlCommand($"""
            create extension pgstattuple;
            alter table cohesive_root_dependencies set (autovacuum_enabled=false);
            alter index {Index} set (fastupdate={(buffered ? "on" : "off")})
            """, sql).ExecuteNonQueryAsync();
        if ((await Pending()).Pages != 0) throw new InvalidOperationException("Dirty initial index");
    }

    async Task<(int Pages, long Tuples)> Pending()
    {
        await using var cmd = new NpgsqlCommand($"select pending_pages,pending_tuples from pgstatginindex('{Index}')", sql);
        await using var reader = await cmd.ExecuteReaderAsync();
        await reader.ReadAsync();
        return (reader.GetInt32(0), reader.GetInt64(1));
    }

    async Task<object> Lookups(Guid scope, string input)
    {
        var observations = new List<object>();
        foreach (var key in new[] { "single", "group", "other" })
        {
            string[] expected = [.. Enumerable.Range(key == "other" ? 2 : 1, key == "single" ? 1 : 20)
                .Select(i => i.ToString("D4"))];
            await using var cmd = new NpgsqlCommand(lookup, sql);
            foreach (var value in new object[] { scope, "", 20, new[] { key }, input })
                cmd.Parameters.AddWithValue(value);
            // Warm once, then use server counters to exclude client-side verification.
            for (int i = 0; i <= 30; i++)
            {
                if (i == 1) await new NpgsqlCommand("select pg_stat_statements_reset()", sql).ExecuteNonQueryAsync();
                await using var reader = await cmd.ExecuteReaderAsync();
                var ids = new List<string>();
                while (await reader.ReadAsync()) ids.Add(reader.GetString(0));
                if (!ids.SequenceEqual(expected)) throw new InvalidOperationException($"Incorrect {key} page");
            }
            await using var stats = new NpgsqlCommand("""
                select calls, rows, total_exec_time, shared_blks_hit, shared_blks_read
                from pg_stat_statements where calls=30 and query like 'select root from %cohesive_root_dependencies%'
                """, sql);
            await using var counts = await stats.ExecuteReaderAsync();
            if (!await counts.ReadAsync()) throw new InvalidOperationException("Missing lookup counters");
            observations.Add(new { key, calls = counts.GetInt64(0), rows = counts.GetInt64(1),
                execMs = counts.GetDouble(2), hits = counts.GetInt64(3), reads = counts.GetInt64(4) });
        }
        return observations;
    }

    public async Task<object> Measure()
    {
        var before = await Pending();
        var limit = (string)(await new NpgsqlCommand("show gin_pending_list_limit", sql).ExecuteScalarAsync())!;
        await new NpgsqlCommand("analyze cohesive_root_dependencies", sql).ExecuteNonQueryAsync();
        Guid scope;
        string input;
        await using (var cmd = new NpgsqlCommand("""
            select scope, substr(token, strpos(token, ':')+1, split_part(token, ':', 1)::int)
            from cohesive_root_dependencies cross join lateral unnest(keys) k(token)
            where root='0001' and right(token, 6)='single'
            """, sql))
        await using (var reader = await cmd.ExecuteReaderAsync())
        {
            if (!await reader.ReadAsync()) throw new InvalidOperationException("Missing fixture key");
            scope = reader.GetGuid(0);
            input = reader.GetString(1);
        }
        var dirty = await Lookups(scope, input);
        if (await Pending() != before) throw new InvalidOperationException("Pending list changed during reads");
        await using var clean = new NpgsqlCommand($"select gin_clean_pending_list('{Index}')", sql);
        var watch = Stopwatch.StartNew();
        var cleaned = (long)(await clean.ExecuteScalarAsync())!;
        watch.Stop();
        var after = await Pending();
        if (after != (0, 0) || cleaned != before.Pages) throw new InvalidOperationException("Incomplete GIN cleanup");
        await using var stats = new NpgsqlCommand("""
            select wal_bytes::bigint from pg_stat_statements where query like 'select gin_clean_pending_list%'
            """, sql);
        var cleanWal = (long)(await stats.ExecuteScalarAsync())!;
        var drained = await Lookups(scope, input);
        return new { limit, before.Pages, before.Tuples, cleaned, cleanMs = watch.Elapsed.TotalMilliseconds,
            cleanWal, dirty, drained, lookup };
    }
}
