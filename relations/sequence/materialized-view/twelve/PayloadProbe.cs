using System.Diagnostics;
using System.Text;
using Npgsql;

// Diagnostic only. Replay the exact strings from a verified rename, one parameter per page.
static class PayloadProbe
{
    public static async Task<object> Replay(NpgsqlConnection sql, List<string> pages, int roots, int size)
    {
        var lengths = pages.Select(s => Encoding.UTF8.GetByteCount(s)).ToArray();
        if (pages.Count != (roots + size - 1) / size)
            throw new InvalidOperationException("Wrong page count");
        await using var transaction = await sql.BeginTransactionAsync();
        var runs = new List<object>();
        for (int pair = -1; pair < 8; pair++)
        for (int position = 0; position < 2; position++)
        {
            bool parse = ((pair + position) & 1) != 0;
            var query = parse ? "select jsonb_array_length($1::jsonb)" : "select octet_length($1::text)";
            await using (var reset = new NpgsqlCommand("select pg_stat_statements_reset()", sql))
                await reset.ExecuteNonQueryAsync();
            var watch = Stopwatch.StartNew();
            for (int page = 0; page < pages.Count; page++)
            {
                await using var command = new NpgsqlCommand(query, sql);
                command.Parameters.AddWithValue(pages[page]);
                int expected = parse ? Math.Min(size, roots - page * size) : lengths[page];
                if (await command.ExecuteScalarAsync() is not int count || count != expected)
                    throw new InvalidOperationException("Unexpected payload result");
            }
            watch.Stop();
            await using var stats = new NpgsqlCommand("""
                select calls, total_plan_time, total_exec_time from pg_stat_statements
                where dbid=(select oid from pg_database where datname=current_database())
                  and toplevel and query=$1
                """, sql);
            stats.Parameters.AddWithValue(query);
            await using var reader = await stats.ExecuteReaderAsync();
            if (!await reader.ReadAsync() || reader.GetInt64(0) != pages.Count)
                throw new InvalidOperationException("Missing payload statement counters");
            if (pair >= 0)
                runs.Add(new { pair, parse, ms = watch.Elapsed.TotalMilliseconds,
                    plan = reader.GetDouble(1), exec = reader.GetDouble(2) });
        }
        await transaction.RollbackAsync();
        return new { roots, size, pages = pages.Count, bytes = lengths.Sum(), runs };
    }
}
