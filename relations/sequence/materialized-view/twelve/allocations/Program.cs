using System.Text.Json;
using Microsoft.Diagnostics.Tracing.Etlx;
using Microsoft.Diagnostics.Tracing.Parsers.Clr;

// Select the first recognizable frame from the allocating leaf outwards. Keep
// framework-only samples separate rather than charging them to an async caller.
static (string Group, string Site) Site(TraceCallStack? stack)
{
    for (; stack is not null; stack = stack.Caller)
    {
        var name = stack.CodeAddress.Method?.FullMethodName;
        if (name == null) continue;
        var group = name switch
        {
            _ when name.StartsWith("Npgsql.") => "Npgsql",
            _ when name.StartsWith("MongoDB.") => "MongoDB",
            _ when name.StartsWith("System.Text.Json.") => "JSON",
            _ when name.StartsWith("Search.") || name.StartsWith("Search+") => "Reference",
            _ when name.StartsWith("Cohesive.Adapters.Postgres.") => "Postgres adapter",
            _ when name.StartsWith("Cohesive.Relations.") && name.Contains("IndependentCollections") => "Independent collections",
            _ when name.StartsWith("Cohesive.Relations.Execution.NestedQueryResultAssembler") => "Nested assembly",
            _ when name.StartsWith("Cohesive.Relations.Authoring.RootedRelation") && name.Contains("<ReadPageAsync>g__Prepare") => "Lookup preparation",
            _ when name.StartsWith("Cohesive.Relations.Authoring.RootedRelation") => "Other rooted relation",
            _ when name.StartsWith("Cohesive.Relations.Execution.RelationQueryInMemorySources")
                || name.StartsWith("Cohesive.Relations.Execution.RootedInputAdmission")
                || name.StartsWith("Cohesive.Relations.Authoring.RelationQuerySuppliedRoot") => "Input binding",
            _ when name.StartsWith("Cohesive.Model.") => "Model",
            _ when name.StartsWith("Cohesive.") => "Other SDK",
            _ => null
        };
        if (group != null) return (group, name.Split('(')[0]);
    }
    return ("Other", "No recognized frame");
}

var file = TraceLog.CreateFromEventPipeDataFile(args[0], options: new TraceLogOptions { KeepAllEvents = true });
using var log = new TraceLog(file);
var phases = args.Length > 1 ? args[1].Split(',') : null;
var ticks = new List<(string Group, string Site, string Type, long Bytes, string? Phase)>();
var windows = new List<long>();
long? current = null;
foreach (var item in log.Events)
{
    if (item.ProviderName == "LoadSearch-Allocation")
    {
        if (item.EventName == "Begin" && current == null) current = 0;
        else if (item.EventName == "End" && current > 0)
        {
            windows.Add(current.Value);
            current = null;
        }
        else throw new InvalidDataException("Unexpected or empty allocation window");
    }
    if (current == null || item is not GCAllocationTickTraceData tick) continue;
    var (group, site) = Site(item.CallStack());
    ticks.Add((group, site, tick.TypeName, tick.AllocationAmount64, phases?[windows.Count]));
    current += tick.AllocationAmount64;
}
if (current != null || windows.Count == 0 || log.EventsLost != 0)
    throw new InvalidDataException("Incomplete allocation trace");

object Groups(string? phase) => ticks.Where(t => t.Phase == phase).GroupBy(t => t.Group).OrderByDescending(g => g.Sum(t => t.Bytes)).Select(g => new
{
    group = g.Key, ticks = g.Count(), bytes = g.Sum(t => t.Bytes),
    sites = g.GroupBy(t => t.Site).OrderByDescending(s => s.Sum(t => t.Bytes)).Take(phases is null ? 3 : 10)
        .Select(s => new { site = s.Key, bytes = s.Sum(t => t.Bytes) }),
    types = g.GroupBy(t => t.Type).OrderByDescending(s => s.Sum(t => t.Bytes)).Take(phases is null ? 3 : 10)
        .Select(s => new { type = s.Key, bytes = s.Sum(t => t.Bytes) })
});
if (phases == null)
    Console.WriteLine(JsonSerializer.Serialize(new { windows, groups = Groups(null), lost = log.EventsLost }));
else
{
    if (phases.Length != windows.Count) throw new InvalidDataException("Missing operation windows");
    var operations = phases.Distinct().ToDictionary(phase => phase, phase => Groups(phase));
    Console.WriteLine(JsonSerializer.Serialize(new { windows, operations, lost = log.EventsLost }));
}
