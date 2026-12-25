using System.Diagnostics;
using System.Runtime.InteropServices;

// Diagnostic only. One sequential view per process. Parallel providers run
// outside the measured intervals. No interval can span an await.
public static class PageCpu
{
    [DllImport("libSystem.B.dylib")]
    static extern ulong clock_gettime_nsec_np(int clock);

    static readonly Dictionary<string, (int Calls, ulong Ns)> cpu = new();
    static readonly Dictionary<string, (int Calls, long Ticks)> detail = new();
    static ulong start;
    static int thread;
    static bool enabled;
    static readonly Process process = Process.GetCurrentProcess();
    static TimeSpan baseline;

    public static void Reset(bool fine)
    {
        cpu.Clear();
        detail.Clear();
        enabled = fine;
        baseline = process.TotalProcessorTime;
    }

    public static void Begin()
    {
        if (thread != 0) throw new InvalidOperationException("Nested CPU region");
        thread = Environment.CurrentManagedThreadId;
        start = clock_gettime_nsec_np(16); // Darwin CLOCK_THREAD_CPUTIME_ID
    }

    public static void End(string phase)
    {
        var ns = checked(clock_gettime_nsec_np(16) - start);
        if (thread != Environment.CurrentManagedThreadId) throw new InvalidOperationException("Thread changed");
        thread = 0;
        var old = cpu.GetValueOrDefault(phase);
        cpu[phase] = (old.Calls + 1, old.Ns + ns);
    }

    public static long Stamp() => enabled ? Stopwatch.GetTimestamp() : 0;

    public static void Record(string phase, long stamp)
    {
        if (!enabled) return;
        var ticks = Stopwatch.GetTimestamp() - stamp;
        var old = detail.GetValueOrDefault(phase);
        detail[phase] = (old.Calls + 1, old.Ticks + ticks);
    }

    public static object Report()
    {
        var elapsed = process.TotalProcessorTime - baseline;
        if (thread != 0 || elapsed <= TimeSpan.Zero) throw new InvalidOperationException("Incomplete CPU window");
        return new {
            processMs = elapsed.TotalMilliseconds,
            threadMs = cpu.ToDictionary(p => p.Key, p => new { calls = p.Value.Calls, ms = p.Value.Ns / 1e6 }),
            elapsedMs = detail.ToDictionary(p => p.Key, p => new { calls = p.Value.Calls,
                ms = p.Value.Ticks * 1000d / Stopwatch.Frequency })
        };
    }
}
