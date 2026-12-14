using System.Diagnostics;
using System.Text.Json;
using Npgsql;

// Observe the real index from a separate statement outside the rebuild timer.
// Keeping the fixture unchanged lets us compare exact ordered memberships.
sealed class GenerationProbe(NpgsqlConnection sql, bool vacuum)
{
    int generation;
    double? vacuumMs;
    JsonElement before;

    public async Task Begin()
    {
        generation++;
        vacuumMs = null;
        if (vacuum && generation == 5)
        {
            var timer = Stopwatch.StartNew();
            await new NpgsqlCommand("vacuum (index_cleanup on) cohesive_root_dependencies", sql).ExecuteNonQueryAsync();
            vacuumMs = timer.Elapsed.TotalMilliseconds;
        }
        before = await Snapshot();
    }

    public async Task<object> End()
    {
        var costs = await RebuildCosts.Read(sql);
        var after = await Snapshot();
        return new { generation, vacuumMs, before, after, costs };
    }

    async Task<JsonElement> Snapshot()
    {
        await using var command = new NpgsqlCommand("""
            with pages as (
                select p.flags
                from generate_series(1, pg_relation_size('cohesive_root_dependencies_by_key')
                     / current_setting('block_size')::int - 1) b
                cross join lateral gin_page_opaque_info(get_raw_page('cohesive_root_dependencies_by_key', b)) p
            )
            select json_build_object(
                'dataPages', (select count(*) from pages where 'data' = any(flags)),
                'indexBytes', pg_relation_size('cohesive_root_dependencies_by_key'),
                'autoVacuum', (select autovacuum_count from pg_stat_user_tables
                               where relid = 'cohesive_root_dependencies'::regclass),
                'published', (select id from cohesive_root_generations where last_root is null),
                'generations', (select count(*) from cohesive_root_generations),
                'documents', (select count(*) from cohesive_root_documents),
                'roots', count(*), 'memberships', coalesce(sum(cardinality(keys)), 0),
                'digest', md5(string_agg(json_build_array(root,keys)::text, ',' order by root))
            )::text from cohesive_root_dependencies
            """, sql);
        return JsonSerializer.Deserialize<JsonElement>((string)(await command.ExecuteScalarAsync())!);
    }
}
