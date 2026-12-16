using System.Diagnostics;

/// <summary>One sequential operation with overlapping SQL and MongoDB source providers.</summary>
public static class StoreTimeline
{
    static readonly List<(string Name, long Start, long End)> spans = [];
    static bool active;

    /// <summary>Keep detailed observations for the large rename only.</summary>
    public static void Start(bool enabled)
    {
        spans.Clear();
        active = enabled;
    }

    /// <summary>Bracket a driver call through materialization or completion.</summary>
    public static IDisposable? Measure(string name) => active ? new Scope(name) : null;

    sealed class Scope(string name) : IDisposable
    {
        readonly long start = Stopwatch.GetTimestamp();
        public void Dispose()
        {
            var end = Stopwatch.GetTimestamp();
            lock (spans) spans.Add((name, start, end));
        }
    }

    /// <summary>Partition source elapsed time at provider boundaries after all calls join.</summary>
    public static object? Finish()
    {
        if (!active) return null;
        active = false;
        double Ms(long ticks) => ticks * 1000d / Stopwatch.Frequency;
        var calls = spans.GroupBy(s => s.Name).ToDictionary(g => g.Key,
            g => new { count = g.Count(), ms = Ms(g.Sum(s => s.End - s.Start)) });
        var events = spans.Where(s => s.Name.StartsWith("sql.") || s.Name.StartsWith("mongo."))
            .SelectMany(s => new[] { (At: s.Start, Sql: s.Name.StartsWith("sql."), Delta: 1),
                                     (At: s.End, Sql: s.Name.StartsWith("sql."), Delta: -1) });
        int sql = 0, mongo = 0;
        long last = 0, sqlOnly = 0, mongoOnly = 0, overlap = 0;
        foreach (var e in events.OrderBy(e => e.At))
        {
            if (sql > 0 && mongo > 0) overlap += e.At - last;
            else if (sql > 0) sqlOnly += e.At - last;
            else if (mongo > 0) mongoOnly += e.At - last;
            if (e.Sql) sql += e.Delta;
            else mongo += e.Delta;
            last = e.At;
        }
        return new { calls, sqlOnly = Ms(sqlOnly), mongoOnly = Ms(mongoOnly), overlap = Ms(overlap) };
    }
}
