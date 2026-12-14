using Microsoft.Diagnostics.Tracing.Etlx;
using Microsoft.Diagnostics.Tracing.Parsers.Clr;
using System.Text.Json;

// Allocation ticks sample about 100 KiB of traffic. A tick's weight is not
// the size of the object that crossed the threshold.
internal static class AllocationStacks
{
    public static void Report(TraceLog trace)
    {
        var sites = new Dictionary<(string Type, string Site), (int Samples, long Weight)>();
        int markers = 0;
        foreach (var e in trace.Events)
        {
            if (e.ProviderName == "ReaderProbe" && (int)e.ID == 1) markers++;
            if (markers != 1 || e is not GCAllocationTickTraceData tick) continue;
            string site = "<unknown>";
            for (var frame = e.CallStack(); frame != null; frame = frame.Caller)
            {
                string method = frame.CodeAddress.FullMethodName ?? "";
                if (method.Length == 0) continue;
                if (site == "<unknown>") site = method;
                if (method.StartsWith("Cohesive.") || method.StartsWith("Fulfillment.") ||
                    method.StartsWith("Npgsql.") || method.StartsWith("Microsoft.AspNetCore."))
                {
                    site = method;
                    break;
                }
            }
            var key = (tick.TypeName, site);
            var prior = sites.GetValueOrDefault(key);
            sites[key] = (prior.Samples + 1, prior.Weight + tick.AllocationAmount64);
        }
        if (markers != 2 || sites.Count == 0) throw new InvalidDataException($"Got {markers} markers and {sites.Count} sites.");
        Console.WriteLine(JsonSerializer.Serialize(sites.Select(s => new {
            type = s.Key.Type, site = s.Key.Site, samples = s.Value.Samples, weight = s.Value.Weight
        }).OrderByDescending(s => s.weight)));
    }
}
