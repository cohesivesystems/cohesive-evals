using System.Diagnostics;
using System.Runtime.CompilerServices;

/// <summary>Disposable stopwatch counters for a single sequential projection worker.</summary>
public static class FanoutProbe
{
    /// <summary>Zero selects original readers, one measures groups, two measures individual fields and three repeats validation.</summary>
    public static int Trial;
    internal enum Part { Empty, Index, Follow, Copy, Guards, Key, Resolve, Scalar, Contract }
    static readonly long[] ticks = new long[9], calls = new long[9];

    /// <summary>Clear aggregate clocks before the timed operation.</summary>
    public static void Reset()
    {
        Array.Clear(ticks);
        Array.Clear(calls);
    }

    [MethodImpl(MethodImplOptions.AggressiveInlining)]
    internal static long Start() => Stopwatch.GetTimestamp();

    [MethodImpl(MethodImplOptions.AggressiveInlining)]
    internal static void End(Part part, long start)
    {
        long elapsed = Stopwatch.GetTimestamp() - start;
        ticks[(int)part] += elapsed;
        calls[(int)part]++;
    }

    /// <summary>Return raw elapsed time, including empty bracket measurements for calibration.</summary>
    public static object? Report() => Trial is 0 or 3 ? null : Enum.GetValues<Part>()
        .Where(p => calls[(int)p] > 0).ToDictionary(p => p.ToString(), p => new {
            calls = calls[(int)p], ms = ticks[(int)p] * 1000d / Stopwatch.Frequency });
}
