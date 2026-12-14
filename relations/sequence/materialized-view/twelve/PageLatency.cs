using System.Diagnostics;
using System.Runtime;

// A single sequential view per disposable process. Bracket awaits as elapsed
// time so scheduling, driver work and database waits stay with the caller.
public static class PageLatency
{
    static readonly Dictionary<string, long> ticks = new();
    static long last;
    static TimeSpan jit, pause;
    static int pages;

    public static void Begin()
    {
        ticks.Clear();
        pages = 0;
        jit = JitInfo.GetCompilationTime();
        pause = GC.GetTotalPauseDuration();
        last = Stopwatch.GetTimestamp();
    }

    public static void End(string phase)
    {
        long now = Stopwatch.GetTimestamp();
        ticks[phase] = ticks.GetValueOrDefault(phase) + now - last;
        if (phase == "projection") pages++;
        last = now;
    }

    public static object Snapshot()
    {
        End("control");
        return new
        {
            pages,
            jitMs = (JitInfo.GetCompilationTime() - jit).TotalMilliseconds,
            pauseMs = (GC.GetTotalPauseDuration() - pause).TotalMilliseconds,
            phases = ticks.ToDictionary(p => p.Key, p => p.Value * 1000d / Stopwatch.Frequency)
        };
    }
}
