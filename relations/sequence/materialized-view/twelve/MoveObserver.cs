using System.Collections.Concurrent;
using System.Diagnostics;
using Npgsql;

// Sample only the live SQL connection. Keep stats traffic in a different database.
sealed class MoveObserver : IDisposable
{
    readonly ConcurrentQueue<(long Start, long End, string Event)> samples = new();
    readonly Thread postgres, heartbeat;
    volatile bool done;

    public MoveObserver(string connection, int pid)
    {
        postgres = new Thread(() =>
        {
            using var db = new NpgsqlConnection(new NpgsqlConnectionStringBuilder(connection)
                { Database = "postgres" }.ConnectionString);
            db.Open();
            using var cmd = new NpgsqlCommand(
                "select coalesce(wait_event, 'running') from pg_stat_activity where pid=$1", db);
            cmd.Parameters.AddWithValue(pid);
            cmd.Prepare();
            while (!done)
            {
                var start = Stopwatch.GetTimestamp();
                var wait = (string?)cmd.ExecuteScalar() ?? throw new InvalidDataException("Lost backend");
                samples.Enqueue((start, Stopwatch.GetTimestamp(), wait));
                Thread.Sleep(1);
            }
        });
        heartbeat = new Thread(() =>
        {
            while (!done)
            {
                var start = Stopwatch.GetTimestamp();
                Thread.Sleep(1);
                samples.Enqueue((start, Stopwatch.GetTimestamp(), "heartbeat"));
            }
        });
        postgres.IsBackground = heartbeat.IsBackground = true;
        postgres.Start();
        heartbeat.Start();
    }

    public object Read()
    {
        var spans = LinuxPhases.Spans;
        var waits = new Dictionary<string, int>();
        double gapMs = 0;
        int ambiguous = 0;
        while (samples.TryDequeue(out var sample))
        {
            if (sample.End <= spans[0].Start || sample.Start >= spans[^1].End)
                continue;
            if (sample.Event == "heartbeat")
            {
                var overlap = Stopwatch.GetElapsedTime(Math.Max(sample.Start, spans[0].Start),
                    Math.Min(sample.End, spans[^1].End));
                gapMs = Math.Max(gapMs, overlap.TotalMilliseconds);
                continue;
            }
            // Only attribute a wait when the entire sampling round trip fits inside one span.
            var phase = spans.Find(s => s.Start <= sample.Start && sample.End <= s.End).Name;
            if (phase == null)
                ambiguous++;
            else
            {
                var key = phase + "/" + sample.Event;
                waits[key] = waits.GetValueOrDefault(key) + 1;
            }
        }
        return new { waits, ambiguous, gapMs };
    }

    public void Dispose()
    {
        done = true;
        postgres.Join();
        heartbeat.Join();
    }
}
