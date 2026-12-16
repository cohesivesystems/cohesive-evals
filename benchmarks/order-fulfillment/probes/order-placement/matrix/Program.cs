using System.Diagnostics;
using System.Text.Json;
using Npgsql;

var trial = int.Parse(args[1]);
var count = int.Parse(args[2]);
var rounds = int.Parse(args[3]);
var options = new NpgsqlConnectionStringBuilder
{
    Host = args[0], Database = "postgres", Username = "postgres", Password = "fixture-only",
    MaxPoolSize = 8, MaxAutoPrepare = 32, AutoPrepareMinUsages = 5
};
await using var db = NpgsqlDataSource.Create(options.ConnectionString);
await Fixture.Create(db);
var stores = new Dictionary<string, IStore> { ["sdk"] = new SdkStore(db), ["csharp"] = new ConventionalStore(db) };
try
{
    foreach (var store in stores.Values) await Fixture.CheckBehavior(db, store);
    var samples = new List<object>();
    const int warmups = 2;
    var scenarios = new[] { ("single", 1, 1), ("parallel", 8, 8), ("contended", 8, 1) };
    for (int round = -warmups; round < rounds; round++)
    for (int step = 0; step < scenarios.Length; step++)
    {
        var (name, clients, skus) = scenarios[(step + trial + round + scenarios.Length) % scenarios.Length];
        var arms = (round + trial) % 2 == 0 ? new[] { "sdk", "csharp" } : new[] { "csharp", "sdk" };
        foreach (var arm in arms)
        {
            var store = stores[arm];
            await Fixture.Reset(db, skus, count * 3);
            var requests = Enumerable.Range(0, count)
                .Select(i => new Request($"o{i}", $"sku{i % skus}", 1 + i % 3, -1)).ToArray();
            var ticks = new long[count];
            var retries = new int[count];
            var orders = new Order?[count];
            var startBytes = GC.GetTotalAllocatedBytes(true);
            var start = Stopwatch.GetTimestamp();
            await Task.WhenAll(Enumerable.Range(0, clients).Select(Worker));
            var elapsed = Stopwatch.GetTimestamp() - start;
            var allocated = GC.GetTotalAllocatedBytes(true) - startBytes;
            for (int i = 0; i < count; i++)
                if (orders[i] != new Order($"o{i}", "local", $"sku{i % skus}", 1 + i % 3, "Submitted"))
                    throw new InvalidDataException($"Wrong committed order {i}");
            await Fixture.VerifyBatch(db, skus, count);
            if (round >= 0)
                samples.Add(new { name, arm, round, clients, skus, elapsed, ticks, retries, allocated });

            async Task Worker(int worker)
            {
                for (int i = worker; i < count; i += clients)
                {
                    var begin = Stopwatch.GetTimestamp();
                    while (true)
                    {
                        var request = requests[i];
                        var stock = await store.ReadStock(request.Sku) ?? throw new InvalidDataException("Missing SKU");
                        var outcome = await store.Commit(request with { Expected = stock.Revision });
                        if (outcome == Outcome.Stale && ++retries[i] < count) continue;
                        if (outcome != Outcome.Placed) throw new InvalidDataException($"Expected placement, got {outcome}");
                        orders[i] = await store.ReadOrder(request.Id);
                        break;
                    }
                    ticks[i] = Stopwatch.GetTimestamp() - begin;
                }
            }
        }
    }
    Console.WriteLine(JsonSerializer.Serialize(new
    {
        trial, count, rounds, warmups, frequency = Stopwatch.Frequency,
        strategies = new { sdk = "BindAtomic", csharp = "Npgsql" },
        checks = new[] { "missing", "invalid", "insufficient", "stale", "replay", "conflict", "rollback", "last-unit", "duplicate" },
        samples
    }));
}
catch (InvalidDataException failure)
{
    Console.WriteLine(JsonSerializer.Serialize(new { failure = failure.Message }));
}
