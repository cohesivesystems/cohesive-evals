using System.Diagnostics;
using System.Runtime.InteropServices;

/// <summary>Continuous process CPU and wall clocks for one sequential Linux rebuild.</summary>
public static class LinuxPhases
{
    [StructLayout(LayoutKind.Sequential)]
    struct Timespec { public long Seconds, Nanoseconds; }

    [DllImport("libc")]
    static extern int clock_gettime(int clock, out Timespec time);

    static readonly Dictionary<string, (long Cpu, long Wall, int Calls)> totals = new();
    static long cpu, wall;
    static string? phase;

    static long Now()
    {
        if (clock_gettime(2, out var time) != 0) // CLOCK_PROCESS_CPUTIME_ID on Linux
            throw new InvalidOperationException("Missing process clock");
        return time.Seconds * 1_000_000_000 + time.Nanoseconds;
    }

    /// <summary>Start before invoking the asynchronous rebuild.</summary>
    public static void Start()
    {
        totals.Clear();
        phase = "control";
        cpu = Now();
        wall = Stopwatch.GetTimestamp();
    }

    /// <summary>Change phases only outside parallel provider calls, after all readers join.</summary>
    public static void Enter(string next)
    {
        if (phase == null) throw new InvalidOperationException("No active rebuild");
        var current = Now();
        var end = Stopwatch.GetTimestamp();
        var old = totals.GetValueOrDefault(phase);
        totals[phase] = (old.Cpu + current - cpu, old.Wall + end - wall, old.Calls + 1);
        phase = next;
        cpu = current;
        wall = end;
    }

    /// <summary>Finish before the independent write and document checks.</summary>
    public static object Finish()
    {
        Enter("done");
        phase = null;
        return totals.ToDictionary(t => t.Key, t => new {
            cpuMs = t.Value.Cpu / 1e6, ms = t.Value.Wall * 1000d / Stopwatch.Frequency, calls = t.Value.Calls
        });
    }
}
