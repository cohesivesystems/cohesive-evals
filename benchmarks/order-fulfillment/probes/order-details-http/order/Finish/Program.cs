using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Fulfillment.Application;

// Exercise the service's own model and adapter after provider decoding.
var request = new FulfillmentQueries(new FulfillmentDomain()).OrderDetails.CompilationRequest;
var assembly = request.DefinitionDocument.Definition.Assembly!;
var graph = request.ShapeDocuments.Single(d => d.Graph.Id == assembly.Shape.GraphId).Graph;
var plan = PostgresNestedProjection<OrderDetails?>.Prepare(assembly, graph,
    ["slot_0", "slot_1", "slot_2", "slot_3", "slot_4", "slot_5"],
    [[], [], [6], [7], [6], [7]], stream: true)!.PrepareJson()!;
var adapter = typeof(PostgresWebJson).Assembly.Location;
var result = new Dictionary<string, double[]>();
var allocations = new Dictionary<string, double[]>();
var inputs = JsonSerializer.Deserialize<Dictionary<string, ReservationSummary[]>>(
    File.ReadAllBytes(args[0]), JsonSerializerOptions.Web)!;
foreach (var (name, rows) in inputs)
{
    var expected = JsonSerializer.SerializeToUtf8Bytes(
        new OrderDetails(name, OrderStatus.Submitted, rows.OrderBy(r => r.Id, StringComparer.Ordinal).ToArray()),
        JsonSerializerOptions.Web);
    var values = rows.Select(r => new object?[] { name, "Submitted", r.Id, r.Sku, r.Quantity, r.AvailableStock, true, true }).ToArray();
    var samples = new double[12];
    var allocated = new double[samples.Length];
    for (var batch = -24; batch < samples.Length; batch++)
    {
        long ticks = 0, bytes = 0;
        for (var i = 0; i < 300; i++)
        {
            var stream = plan.Begin();
            foreach (var row in values) stream.Add(row);
            var initial = GC.GetAllocatedBytesForCurrentThread();
            var start = Stopwatch.GetTimestamp();
            var success = stream.TryFinish(default, out var json);
            ticks += Stopwatch.GetTimestamp() - start;
            bytes += GC.GetAllocatedBytesForCurrentThread() - initial;
            if (!success || json is not { } data || data.ChildCount != rows.Length || !data.Bytes.Span.SequenceEqual(expected))
                throw new InvalidOperationException($"JSON mismatch for {name}");
        }
        if (batch >= 0)
        {
            samples[batch] = ticks * 1e6 / (300 * Stopwatch.Frequency);
            allocated[batch] = bytes / 300.0;
        }
    }
    result.Add(name, samples);
    allocations.Add(name, allocated);
}
Console.WriteLine(JsonSerializer.Serialize(new {
    adapterSha256 = Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(adapter))),
    meanUsByBatch = result, bytesByBatch = allocations
}));
