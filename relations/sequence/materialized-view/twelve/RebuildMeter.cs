using System.Diagnostics;

// Copied into the disposable SDK only. One sequential rebuild per process.
// Every interval is synchronous and disjoint, including the per-child intervals.
public static class RebuildMeter
{
    static readonly Dictionary<string, (int Count, long Bytes, long Ticks)> Totals = new();
    static long startBytes, startTicks;
    static int thread;

    public static void Reset() => Totals.Clear();

    public static void Start()
    {
        if (thread != 0) throw new InvalidOperationException("Nested measurement");
        thread = Environment.CurrentManagedThreadId;
        startTicks = Stopwatch.GetTimestamp();
        startBytes = GC.GetAllocatedBytesForCurrentThread();
    }

    public static void Stop(string phase)
    {
        var bytes = GC.GetAllocatedBytesForCurrentThread() - startBytes;
        var ticks = Stopwatch.GetTimestamp() - startTicks;
        if (thread != Environment.CurrentManagedThreadId) throw new InvalidOperationException("Cross-thread interval");
        thread = 0;
        var old = Totals.GetValueOrDefault(phase);
        Totals[phase] = (old.Count + 1, old.Bytes + bytes, old.Ticks + ticks);
    }

    public static object Read() => Totals.ToDictionary(p => p.Key,
        p => new { count = p.Value.Count, bytes = p.Value.Bytes, ms = p.Value.Ticks * 1000d / Stopwatch.Frequency });
}
