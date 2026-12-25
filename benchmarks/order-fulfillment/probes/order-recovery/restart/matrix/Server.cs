using System.Diagnostics;
using Npgsql;

// Collect observations independently of the worker whose connection was lost.
static class Server
{
    static NpgsqlConnection Admin(string host) =>
        new(CommitFault.Connection(host) + ";Database=postgres;Pooling=false;Timeout=2");

    public static async Task Prepare(string host)
    {
        await using var db = Admin(host);
        await db.OpenAsync();
        await new NpgsqlCommand("""
            CREATE TABLE restart_log (
                prior int PRIMARY KEY, current_pid int UNIQUE, backend int, barrier text,
                status int, redo_start pg_lsn, redo_end pg_lsn, started timestamptz UNIQUE)
            """, db).ExecuteNonQueryAsync();
    }

    public static async Task<object> Before(string host)
    {
        await using var db = Admin(host);
        await db.OpenAsync();
        await new NpgsqlCommand("CHECKPOINT", db).ExecuteNonQueryAsync();
        await using var reader = await new NpgsqlCommand("""
            SELECT system_identifier::text, pg_postmaster_start_time(), redo_lsn::text,
                current_setting('fsync'), current_setting('full_page_writes')
            FROM pg_control_system(), pg_control_checkpoint()
            """, db).ExecuteReaderAsync();
        await reader.ReadAsync();
        return new
        {
            cluster = reader.GetString(0), started = reader.GetDateTime(1).Ticks,
            checkpointRedo = reader.GetString(2), fsync = reader.GetString(3), fullPages = reader.GetString(4)
        };
    }

    public static async Task<object> Restarted(string host)
    {
        var timer = Stopwatch.StartNew();
        while (timer.Elapsed < TimeSpan.FromSeconds(25))
        {
            await Task.Delay(100);
            await using var db = Admin(host);
            try { await db.OpenAsync(); }
            catch (NpgsqlException error) when (error.IsTransient || error.SqlState == "57P03")
            {
                continue;
            }
            await using var reader = await new NpgsqlCommand("""
                SELECT system_identifier::text, started, prior, current_pid, backend, barrier,
                    status, redo_start::text, redo_end::text, pg_is_in_recovery(), pg_current_wal_flush_lsn()::text
                FROM restart_log, pg_control_system() WHERE started = pg_postmaster_start_time()
                """, db).ExecuteReaderAsync();
            if (!await reader.ReadAsync()) continue;
            return new
            {
                cluster = reader.GetString(0), started = reader.GetDateTime(1).Ticks,
                prior = reader.GetInt32(2), current = reader.GetInt32(3), backend = reader.GetInt32(4),
                barrier = reader.GetString(5), status = reader.GetInt32(6), redoStart = reader.GetString(7),
                redoEnd = reader.GetString(8), inRecovery = reader.GetBoolean(9), flushed = reader.GetString(10)
            };
        }
        throw new TimeoutException("Missing PostgreSQL crash recovery record");
    }
}
