using Microsoft.Diagnostics.Tracing.Etlx;
using System.Text.Json;

// Only keep aggregate method names and counts. External samples can include
// socket waits and idle worker threads and are excluded from managed shares.
var path = Path.GetFullPath(args[0]);
var etlx = TraceLog.CreateFromEventPipeDataFile(path);
using var trace = new TraceLog(etlx);
if (trace.EventsLost != 0) throw new InvalidDataException("EventPipe lost events.");
if (args.Length == 2 && args[1] == "--allocations")
{
    AllocationStacks.Report(trace);
    return;
}
var leaves = new Dictionary<string, int>();
var inclusive = new Dictionary<string, int>();
var phases = new List<double>();
int managed = 0, external = 0;
foreach (var e in trace.Events)
{
    if (e.ProviderName == "ReaderProbe" && (int)e.ID == 1)
        phases.Add(e.TimeStampRelativeMSec);
    if (phases.Count != 1 || e.ProviderName != "Microsoft-DotNETCore-SampleProfiler") continue;
    if (e.PayloadValue(0)?.ToString() != "Managed")
    {
        external++;
        continue;
    }

    managed++;
    var stack = e.CallStack();
    var leaf = stack?.CodeAddress.FullMethodName;
    if (string.IsNullOrEmpty(leaf)) leaf = "<unknown>";
    leaves[leaf] = leaves.GetValueOrDefault(leaf) + 1;
    var seen = new HashSet<string>();
    for (; stack != null; stack = stack.Caller)
    {
        var frame = stack.CodeAddress.FullMethodName ?? "";
        if (frame.StartsWith("Npgsql.NpgsqlDataReader", StringComparison.Ordinal)) seen.Add("reader");
        if (frame.StartsWith("Npgsql.", StringComparison.Ordinal)) seen.Add("npgsql");
        if (frame.StartsWith("System.Text.Json.", StringComparison.Ordinal)) seen.Add("json");
        if (frame.Contains("PostgresNestedProjection", StringComparison.Ordinal)) seen.Add("projection");
        if (frame.Contains("GetByteCount", StringComparison.Ordinal)) seen.Add("byteCount");
        if (frame.Contains("Sort", StringComparison.Ordinal) || frame.Contains("CompareOrdinal", StringComparison.Ordinal))
            seen.Add("sorting");
        if (frame.Contains("SeekToColumn", StringComparison.Ordinal)) seen.Add("columnSeek");
        if (frame.StartsWith("Microsoft.AspNetCore.", StringComparison.Ordinal)) seen.Add("aspNet");
    }
    foreach (var name in seen) inclusive[name] = inclusive.GetValueOrDefault(name) + 1;
}
if (phases.Count != 2 || managed == 0)
    throw new InvalidDataException($"Expected two boundaries and managed samples, got {phases.Count} and {managed}.");
Console.WriteLine(JsonSerializer.Serialize(new
{
    managed, external, durationMs = phases[1] - phases[0], inclusive,
    topLeaves = leaves.OrderByDescending(pair => pair.Value).Take(30).ToDictionary()
}));
