using System.Diagnostics;
using System.Text.Json;

// Sample outside the load generator and Kestrel. Reply to clock probes on
// a different thread, so a slow Docker control socket cannot stall sampling.
if (Stopwatch.Frequency != 1_000_000_000) throw new InvalidOperationException();
var samples = new List<Sample>(65536);
var finished = new ManualResetEventSlim();
var monitor = new Thread(() =>
{
    while (!finished.IsSet)
    {
        long before = Stopwatch.GetTimestamp();
        long vm = Pressure("/proc/pressure/cpu");
        long group = Pressure("/sys/fs/cgroup/cpu.pressure");
        var throttle = File.ReadLines("/sys/fs/cgroup/cpu.stat")
            .Single(line => line.StartsWith("throttled_usec "));
        samples.Add(new Sample(before, Stopwatch.GetTimestamp(), vm, group,
            long.Parse(throttle.AsSpan("throttled_usec ".Length)), GC.GetTotalPauseDuration().Ticks));
        Thread.Sleep(1);
    }
});
monitor.Start();
while (Console.ReadLine() == "sync")
    Console.WriteLine(Stopwatch.GetTimestamp());
finished.Set();
monitor.Join();
File.WriteAllText(args.Single(), JsonSerializer.Serialize(samples, JsonSerializerOptions.Web));

static long Pressure(string file)
{
    var line = File.ReadLines(file).Single(line => line.StartsWith("some "));
    return long.Parse(line.AsSpan(line.IndexOf("total=", StringComparison.Ordinal) + 6));
}

record struct Sample(long Begin, long At, long VmUs, long GroupUs, long ThrottleUs, long Pause);
