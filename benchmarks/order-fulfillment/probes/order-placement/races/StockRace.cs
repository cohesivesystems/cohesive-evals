using System.Diagnostics;
using Npgsql;

static class StockRace
{
    // Each wave targets a fresh SKU. No client-side lock or shared revision hint
    // determines admission. A stale caller must observe the stock again.
    internal static async Task<object> Run(NpgsqlDataSource db, IStore store,
        string arm, int round, string name, int clients, int skus, int count)
    {
        int units = name switch
        {
            "last" => 1,
            "scarce" => 4,
            "duplicates" or "conflicts" => 2,
            _ => throw new InvalidDataException("Unknown stock race")
        };
        if (clients != 8 || clients * skus != count)
            throw new InvalidDataException("Invalid stock race dimensions");
        await Fixture.Reset(db, skus, units);
        var requests = Enumerable.Range(0, count).Select(i =>
        {
            int key = name switch
            {
                "duplicates" => i / 2,
                "conflicts" => i / clients,
                _ => i
            };
            int quantity = name == "conflicts" ? 1 + i % 2 : 1;
            return new Request($"o{key}", $"sku{i / clients}", quantity, -1);
        }).ToArray();

        // A stale result requires a newer revision with stock still available.
        // Each writer takes at least one unit, bounding attempts by initial stock.
        var reads = new Stock[count * units];
        var outcomes = new Outcome[reads.Length];
        var captures = arm == "csharp" ? null :
            Enumerable.Range(0, reads.Length).Select(_ => new Capture()).ToArray();
        var retries = new int[count];
        var ticks = new long[count];
        var starts = new long[count];
        var workers = new Task[clients];
        var startBytes = GC.GetTotalAllocatedBytes(true);
        var cpuStart = CpuClock.Now();
        var start = Stopwatch.GetTimestamp();
        for (int wave = 0; wave < skus; wave++)
        {
            for (int client = 0; client < clients; client++)
                workers[client] = Place(wave * clients + client);
            await Task.WhenAll(workers);
        }
        var elapsed = Stopwatch.GetTimestamp() - start;
        var cpuNs = CpuClock.Now() - cpuStart;
        var allocated = GC.GetTotalAllocatedBytes(true) - startBytes;

        var winners = requests.Where((_, i) => outcomes[i * units + retries[i]] == Outcome.Placed).ToArray();
        await Verify(db, winners, skus, units);
        var histories = requests.Select((request, i) => new
        {
            request.Id, request.Sku, request.Quantity,
            attempts = Enumerable.Range(i * units, retries[i] + 1).Select(slot => new
            {
                read = reads[slot],
                outcome = outcomes[slot].ToString(),
                record = captures?[slot].Read()
            }).ToArray()
        }).ToArray();
        return new { name, arm, round, clients, skus, units, cpuNs, elapsed, ticks, starts, retries, allocated, histories };

        async Task Place(int i)
        {
            var request = requests[i];
            var begin = Stopwatch.GetTimestamp();
            starts[i] = begin - start;
            while (true)
            {
                int slot = i * units + retries[i];
                var stock = await store.ReadStock(request.Sku)
                    ?? throw new InvalidDataException("Missing race stock");
                reads[slot] = stock;
                outcomes[slot] = await store.Commit(request with { Expected = stock.Revision }, captures?[slot]);
                captures?[slot].Read();
                if (outcomes[slot] != Outcome.Stale) break;
                if (++retries[i] >= units)
                    throw new InvalidDataException("Retry did not advance inventory");
            }
            ticks[i] = Stopwatch.GetTimestamp() - begin;
        }
    }

    // Reported winners must match all durable effects. Replay separately proves
    // the winner set and every losing attempt are legal for this input.
    static async Task Verify(NpgsqlDataSource db, Request[] winners, int skus, int units)
    {
        await using var command = db.CreateCommand("""
            WITH expected AS (
                SELECT id, 'local' AS tenant, sku, quantity
                FROM unnest($1::text[], $2::text[], $3::int[]) AS w(id, sku, quantity)
            ), balances AS (
                SELECT sku AS id, tenant, $4 - sum(quantity), count(*), count(*)
                FROM expected GROUP BY sku, tenant
                UNION ALL SELECT 'sku0', 'other', 99, 0, 0
            )
            SELECT (SELECT count(*) = $5 FROM orders)
                AND (SELECT count(*) = $5 FROM reservations)
                AND (SELECT count(*) = $5 FROM outbox)
                AND (SELECT count(*) = $6 FROM stock)
                AND NOT EXISTS (SELECT *, 'Submitted', 0 FROM expected EXCEPT TABLE orders)
                AND NOT EXISTS (SELECT *, 0 FROM expected EXCEPT TABLE reservations)
                AND NOT EXISTS (SELECT *, 'OrderPlaced', 0 FROM expected EXCEPT TABLE outbox)
                AND NOT EXISTS (TABLE balances EXCEPT TABLE stock)
            """);
        command.Parameters.AddWithValue(winners.Select(r => r.Id).ToArray());
        command.Parameters.AddWithValue(winners.Select(r => r.Sku).ToArray());
        command.Parameters.AddWithValue(winners.Select(r => r.Quantity).ToArray());
        command.Parameters.AddWithValue(units);
        command.Parameters.AddWithValue(winners.Length);
        command.Parameters.AddWithValue(skus + 1);
        if (await command.ExecuteScalarAsync() is not true)
            throw new InvalidDataException("Durable stock or order effects disagree with winning attempts");
    }
}
