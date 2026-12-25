using System.Text.Json;
using Microsoft.Diagnostics.Tracing.Etlx;
using Microsoft.Diagnostics.Tracing.EventPipe;

// External includes idle threads. Even Managed can catch a thread returning
// from a wait. Keep those samples visible and separate from component stacks.
static (string Group, string Site) Classify(TraceCallStack? stack)
{
    string? leaf = null;
    for (; stack != null; stack = stack.Caller)
    {
        var name = stack.CodeAddress.Method?.FullMethodName?.Split('(')[0];
        if (name == null) continue;
        leaf ??= name;
        var group = name switch
        {
            _ when name.StartsWith("System.Threading.LowLevelLifoSemaphore.Wait")
                || name.StartsWith("System.Threading.WaitHandle.Wait")
                || name.StartsWith("System.Net.Sockets.SocketAsyncEngine.EventLoop") => "Wait or event loop",
            _ when name.StartsWith("System.Threading.Thread.<PollGC>") => "GC poll",
            _ when name.StartsWith("Npgsql.") => "Npgsql",
            _ when name.StartsWith("MongoDB.") => "MongoDB",
            _ when name.StartsWith("System.Text.Json.") => "JSON",
            _ when name.StartsWith("Cohesive.Adapters.Postgres.") => "Postgres adapter",
            _ when name.StartsWith("Cohesive.") => "Other SDK",
            _ when name.StartsWith("Search.") || name.StartsWith("Search+") => "Reference",
            _ => null
        };
        if (group != null) return (group, name);
    }
    return ("Other", leaf ?? "Unresolved");
}

static object Analyze(string path)
{
    var file = TraceLog.CreateFromEventPipeDataFile(path, options: new TraceLogOptions { KeepAllEvents = true });
    using var log = new TraceLog(file);
    var windows = new List<object>();
    var frames = new List<(string Group, string Site)>();
    int external = 0;
    double? start = null;
    foreach (var item in log.Events)
    {
        if (item.ProviderName == "LoadSearch-Allocation")
        {
            if (item.EventName == "Begin" && start == null) start = item.TimeStampRelativeMSec;
            else if (item.EventName == "End" && start != null && frames.Count > 0)
            {
                var groups = frames.GroupBy(f => f.Group).OrderByDescending(g => g.Count()).Select(g => new
                {
                    group = g.Key, count = g.Count(),
                    sites = g.GroupBy(f => f.Site).OrderByDescending(s => s.Count()).Take(5)
                        .Select(s => new { site = s.Key, count = s.Count() }).ToArray()
                }).ToArray();
                windows.Add(new { ms = item.TimeStampRelativeMSec - start.Value, external, managed = frames.Count, groups });
                frames.Clear();
                external = 0;
                start = null;
            }
            else throw new InvalidDataException("Unexpected sample window");
        }
        if (start == null || item is not ClrThreadSampleTraceData sample) continue;
        if (sample.Type == ClrThreadSampleType.External) external++;
        else if (sample.Type == ClrThreadSampleType.Managed) frames.Add(Classify(item.CallStack()));
        else throw new InvalidDataException("Invalid thread sample");
    }
    if (start != null || windows.Count != 3 || log.EventsLost != 0)
        throw new InvalidDataException("Incomplete sample trace");
    return new { windows, lost = log.EventsLost };
}

Console.WriteLine(JsonSerializer.Serialize(new { flat = Analyze(args[0]), skew = Analyze(args[1]) },
    new JsonSerializerOptions { WriteIndented = true }));
