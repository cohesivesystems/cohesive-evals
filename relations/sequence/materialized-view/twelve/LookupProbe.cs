using System.Text.Json;
using Npgsql;

// Only the foreground session runs ApplyAsync. Capture its executed plans
// through notices so inspection needs no server log parsing or SQL replay.
sealed class LookupProbe(NpgsqlConnection sql)
{
    readonly List<JsonElement> plans = [];
    readonly List<double> times = [];
    string start = "";

    public async Task Initialize()
    {
        await new NpgsqlCommand("""
            create extension pg_walinspect;
            load 'auto_explain';
            set auto_explain.log_level = notice;
            set auto_explain.log_format = json;
            set auto_explain.log_analyze = on;
            set auto_explain.log_buffers = on;
            set auto_explain.log_wal = on;
            set auto_explain.log_timing = off;
            """, sql).ExecuteNonQueryAsync();
        sql.Notice += (_, e) =>
        {
            string text = e.Notice.MessageText;
            if (!text.Contains("cohesive_root_dependencies") || !text.Contains("Query Text")) return;
            times.Add(double.Parse(text[(text.IndexOf(':')+1)..text.IndexOf(" ms")],
                System.Globalization.CultureInfo.InvariantCulture));
            plans.Add(JsonSerializer.Deserialize<JsonElement>(text[text.IndexOf('{')..]));
        };
    }

    public async Task Begin()
    {
        plans.Clear();
        times.Clear();
        start = (string)(await new NpgsqlCommand("select pg_current_wal_insert_lsn()::text",sql).ExecuteScalarAsync())!;
        await new NpgsqlCommand("set auto_explain.log_min_duration = 0",sql).ExecuteNonQueryAsync();
    }

    public async Task<object> End(string mode, string[] expected)
    {
        await new NpgsqlCommand("set auto_explain.log_min_duration = -1",sql).ExecuteNonQueryAsync();
        // A committed Apply has flushed its records. Restrict inspection to
        // the dependency heap in this database, excluding documents and GIN.
        await using var command = new NpgsqlCommand("""
            select coalesce(json_agg(t),'[]')::text from (
              select resource_manager, record_type, count(*) as records, sum(fpi_length) as images,
                     sum(record_length) as bytes
              from pg_get_wal_records_info($1::pg_lsn, pg_current_wal_flush_lsn())
              where block_ref like ('%/' || (select oid from pg_database where datname=current_database())
                    || '/' || pg_relation_filenode('cohesive_root_dependencies') || ' %')
              group by resource_manager,record_type order by 1,2
            ) t
            """,sql);
        command.Parameters.AddWithValue(start);
        var wal = JsonSerializer.Deserialize<JsonElement>((string)(await command.ExecuteScalarAsync())!);
        var reverse = plans.Where(p => p.GetProperty("Query Text").GetString()!.StartsWith("select root from")).ToArray();
        var writes = plans.Where(p => p.GetProperty("Query Text").GetString()!.StartsWith("with packed")).ToArray();
        int pages = (expected.Length + 49) / 50;
        if (reverse.Length != pages + 1 || writes.Length != pages || wal.GetArrayLength() == 0)
            throw new InvalidOperationException($"Missing plan or WAL evidence: {reverse.Length}/{writes.Length}/{wal}");
        var reverseMs = times.Where((_, i) => plans[i].GetProperty("Query Text").GetString()!.StartsWith("select root from"));
        return new { mode, wal, reverse, writes, reverseMs };
    }
}
