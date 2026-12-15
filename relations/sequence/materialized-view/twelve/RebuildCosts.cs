using Npgsql;

// One database per process, no overlapping operations. Top-level statements
// include trigger and cascade execution, so exclude nested statements.
static class RebuildCosts
{
    public static async Task<object[]> Read(NpgsqlConnection sql)
    {
        await using var cmd = new NpgsqlCommand("""
            select query, calls, rows, total_plan_time, total_exec_time, wal_bytes::bigint
            from pg_stat_statements
            where dbid=(select oid from pg_database where datname=current_database())
              and toplevel and query not like '%pg_stat_statements%'
            order by query
            """, sql);
        await using var reader = await cmd.ExecuteReaderAsync();
        var observations = new List<object>();
        while (await reader.ReadAsync())
            observations.Add(new { query = reader.GetString(0), calls = reader.GetInt64(1), rows = reader.GetInt64(2),
                planMs = reader.GetDouble(3), execMs = reader.GetDouble(4), walBytes = reader.GetInt64(5) });
        return observations.ToArray();
    }
}
