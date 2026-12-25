using System.Diagnostics;
using Npgsql;

// Observe the old primary, the streaming standby, then the same standby
// after promotion. New connections always specify the selected node's port.
static class Server
{
    static NpgsqlConnection Admin(string host) =>
        new(CommitFault.Connection(host) + ";Database=postgres;Pooling=false;Timeout=2");

    public static async Task Prepare(string host)
    {
        await using var db = Admin(host);
        await db.OpenAsync();
        await new NpgsqlCommand("""
            CREATE TABLE promotion_log (
                prior int PRIMARY KEY, promoted int UNIQUE, backend int, barrier text,
                status int, boundary pg_lsn, received pg_lsn, replayed pg_lsn,
                pause text, started timestamptz UNIQUE)
            """, db).ExecuteNonQueryAsync();
    }

    public static async Task<object> Before(string host, string next)
    {
        await using var db = Admin(host);
        await db.OpenAsync();
        var timer = Stopwatch.StartNew();
        while (timer.Elapsed < TimeSpan.FromSeconds(45))
        {
            await using var query = new NpgsqlCommand("""
                SELECT system_identifier::text, pg_postmaster_start_time(), timeline_id,
                    pg_current_wal_flush_lsn()::text, current_setting('fsync'), current_setting('full_page_writes')
                FROM pg_control_system(), pg_control_checkpoint()
                WHERE NOT pg_is_in_recovery() AND EXISTS (
                    SELECT FROM pg_stat_replication WHERE application_name='shipping_standby'
                    AND sync_state='sync' AND state='streaming' AND replay_lsn IS NOT NULL)
                """, db);
            await using var leader = await query.ExecuteReaderAsync();
            if (!await leader.ReadAsync())
            {
                await Task.Delay(100);
                continue;
            }
            await using var copy = Admin(next);
            await copy.OpenAsync();
            await using var follower = await new NpgsqlCommand("""
                SELECT system_identifier::text, pg_postmaster_start_time(), pg_is_in_recovery(),
                    sender_port, received_tli, current_setting('fsync'), current_setting('full_page_writes')
                FROM pg_control_system(), pg_stat_wal_receiver WHERE status='streaming'
                """, copy).ExecuteReaderAsync();
            if (!await follower.ReadAsync()) continue;
            return new
            {
                cluster = leader.GetString(0), started = leader.GetDateTime(1).Ticks, timeline = leader.GetInt32(2),
                flushed = leader.GetString(3), fsync = leader.GetString(4), fullPages = leader.GetString(5),
                port = db.Port, nextPort = copy.Port, sender = follower.GetInt32(3),
                standbyCluster = follower.GetString(0), standbyStarted = follower.GetDateTime(1).Ticks,
                inRecovery = follower.GetBoolean(2), receivedTimeline = follower.GetInt32(4),
                standbyFsync = follower.GetString(5), standbyFullPages = follower.GetString(6)
            };
        }
        throw new TimeoutException("No synchronous streaming standby");
    }

    public static async Task PauseApply(NpgsqlConnection primary)
    {
        var standby = new NpgsqlConnectionStringBuilder(primary.ConnectionString)
        {
            Port = primary.Port + 1, Password = "fixture-only", Pooling = false
        };
        await using var copy = new NpgsqlConnection(standby.ConnectionString);
        await copy.OpenAsync();
        await new NpgsqlCommand("SELECT pg_wal_replay_pause()", copy).ExecuteNonQueryAsync();
        var timer = Stopwatch.StartNew();
        while (timer.Elapsed < TimeSpan.FromSeconds(10))
        {
            if (await new NpgsqlCommand("SELECT pg_get_wal_replay_pause_state()", copy).ExecuteScalarAsync() is "paused")
                return;
            await Task.Delay(50);
        }
        throw new TimeoutException("Standby did not pause WAL apply");
    }

    public static async Task<object> Promoted(string host)
    {
        await using var db = Admin(host);
        await db.OpenAsync();
        var timer = Stopwatch.StartNew();
        while (timer.Elapsed < TimeSpan.FromSeconds(25))
        {
            await Task.Delay(100);
            await using var reader = await new NpgsqlCommand("""
                SELECT system_identifier::text, started, prior, promoted, backend, barrier, status,
                    boundary::text, received::text, replayed::text, pause, pg_is_in_recovery(),
                    pg_last_wal_replay_lsn()::text, timeline_id, pg_current_wal_flush_lsn()::text
                FROM promotion_log, pg_control_system(), pg_control_checkpoint()
                WHERE started = pg_postmaster_start_time() AND NOT pg_is_in_recovery()
                """, db).ExecuteReaderAsync();
            if (!await reader.ReadAsync()) continue;
            return new
            {
                cluster = reader.GetString(0), started = reader.GetDateTime(1).Ticks,
                prior = reader.GetInt32(2), current = reader.GetInt32(3), backend = reader.GetInt32(4),
                barrier = reader.GetString(5), status = reader.GetInt32(6), boundary = reader.GetString(7),
                received = reader.GetString(8), replayed = reader.GetString(9), pause = reader.GetString(10),
                inRecovery = reader.GetBoolean(11), applied = reader.GetString(12), timeline = reader.GetInt32(13),
                flushed = reader.GetString(14), port = db.Port
            };
        }
        throw new TimeoutException("Missing PostgreSQL promotion record");
    }
}
