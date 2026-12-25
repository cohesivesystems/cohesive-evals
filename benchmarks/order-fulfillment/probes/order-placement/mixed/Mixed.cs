using System.Diagnostics;
using Npgsql;

// Each worker owns a disjoint sequence of SKUs. The one stale revision per
// sequence is deliberate, so even a single client must refresh and retry.
static class Mixed
{
    const int Width = 8;

    static Request[] Schedule(int skus)
    {
        var requests = new List<Request>(Width * skus);
        for (int group = 0; group < skus; group++)
        {
            string sku = $"sku{group}";
            Request Input(int position)
            {
                int id = position * skus + group;
                return new($"o{id}", sku, 1 + id % 3, position);
            }

            var first = Input(0);
            requests.Add(first);
            requests.Add(first);
            requests.Add(first with { Quantity = first.Quantity + 1 });
            requests.Add(Input(1) with { Quantity = 4 * skus * 3 + 1 });
            requests.Add(first with { Sku = "absent" });
            requests.Add(Input(1) with { Expected = 0 });
            requests.Add(Input(2));
            requests.Add(Input(3));
        }
        return requests.ToArray();
    }

    internal static async Task<object> Run(NpgsqlDataSource db, IStore store,
        string arm, int round, string name, int clients, int skus, int count)
    {
        var requests = Schedule(skus);
        if (count != requests.Length || skus % clients != 0)
            throw new InvalidDataException("Incomplete placement sequence");
        int placed = 4 * skus;
        await Fixture.Reset(db, skus, placed * 3);
        var ticks = new long[count];
        var retries = new int[count];
        var attempts = new Outcome[count + skus];
        var refreshed = new Request[skus];
        var captures = arm is "sdk" or "evidence"
            ? Enumerable.Range(0, attempts.Length).Select(_ => new Capture()).ToArray() : null;
        var startBytes = GC.GetTotalAllocatedBytes(true);
        var cpuStart = CpuClock.Now();
        var start = Stopwatch.GetTimestamp();
        await Task.WhenAll(Enumerable.Range(0, clients).Select(Worker));
        var elapsed = Stopwatch.GetTimestamp() - start;
        var cpuNs = CpuClock.Now() - cpuStart;
        var allocated = GC.GetTotalAllocatedBytes(true) - startBytes;

        // Check all four tables including the untouched tenant after every batch.
        await Fixture.VerifyBatch(db, skus, placed);
        return new
        {
            name, arm, round, clients, skus, cpuNs, elapsed, ticks, retries, allocated,
            inputs = requests.Concat(refreshed).ToArray(),
            results = attempts.Select(outcome => outcome.ToString()).ToArray(),
            records = captures?.Select(capture => capture.Read()).ToArray()
        };

        async Task Worker(int worker)
        {
            for (int group = worker; group < skus; group += clients)
            for (int i = group * Width; i < (group + 1) * Width; i++)
            {
                var request = requests[i];
                var begin = Stopwatch.GetTimestamp();
                attempts[i] = await store.Commit(request, captures?[i]);
                captures?[i].Read();
                if (attempts[i] == Outcome.Stale)
                {
                    if (refreshed[group] != null)
                        throw new InvalidDataException("Extra stale attempt");
                    retries[i]++;
                    var stock = await store.ReadStock(request.Sku)
                        ?? throw new InvalidDataException("Missing stock on retry");
                    var retry = request with { Expected = stock.Revision };
                    refreshed[group] = retry;
                    int index = count + group;
                    attempts[index] = await store.Commit(retry, captures?[index]);
                    captures?[index].Read();
                    if (attempts[index] != Outcome.Placed)
                        throw new InvalidDataException("Retry failed");
                }
                ticks[i] = Stopwatch.GetTimestamp() - begin;
            }
        }
    }
}
