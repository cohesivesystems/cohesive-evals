using System.Diagnostics;

// Disposable diagnostic. Only one operation runs per process. Each measured
// section is synchronous and outside the concurrent provider calls.
public static class FanoutProbe
{
    public static int Trial;
    public static bool Reuse => Trial is 1 or 3;
    public static bool Larger => Trial is 2 or 3;
    public enum Part { Empty, Group, RootOrder, ReadRoot, FindChildren, ReadChild, ChildDto, Sort, Array, RootDto }
    static readonly long[] ticks = new long[10], bytes = new long[10], calls = new long[10];

    public static void Reset()
    {
        System.Array.Clear(ticks);
        System.Array.Clear(bytes);
        System.Array.Clear(calls);
    }

    public static (long Tick, long Bytes) Begin() => Trial == 4
        ? (Stopwatch.GetTimestamp(), GC.GetAllocatedBytesForCurrentThread()) : default;

    public static void End(Part part, (long Tick, long Bytes) start)
    {
        if (Trial != 4) return;
        var end = Stopwatch.GetTimestamp();
        var slot = (int)part;
        bytes[slot] += GC.GetAllocatedBytesForCurrentThread() - start.Bytes;
        ticks[slot] += end - start.Tick;
        calls[slot]++;
    }

    public static object? Report() => Trial != 4 ? null : Enum.GetValues<Part>().ToDictionary(
        p => p.ToString(), p => new { calls = calls[(int)p], bytes = bytes[(int)p],
            ms = ticks[(int)p] * 1000d / Stopwatch.Frequency });
}
