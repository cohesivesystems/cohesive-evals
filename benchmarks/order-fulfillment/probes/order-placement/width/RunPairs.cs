using System.Diagnostics;
using System.Text.Json;
using Npgsql;

static partial class Fixture
{
    internal static async Task Seed(NpgsqlDataSource db, int width, int count, bool shared, bool reject)
    {
        int rows = count * (width - 1) + (shared ? count / RunPairs.Clients : count);
        await Reset(db, rows, 16);
        if (reject) await Execute(db, $"UPDATE stock SET available=0 WHERE tenant='local' AND id='sku{rows-1}'");
    }

    // Reconstruct every expected row from the schedule, independently of the request objects.
    internal static Task VerifyWide(NpgsqlDataSource db, int width, int count, bool shared, bool reject)
    {
        int rows = count * (width - 1) + (shared ? count / RunPairs.Clients : count);
        int placed = reject ? 0 : count;
        return Require(db, $"""
            WITH lines AS (
                SELECT i, j, 'sku'||(j*{count}+CASE WHEN {shared} AND j={width-1} THEN i/8 ELSE i END) AS sku,
                    CASE WHEN j={width-1} THEN 2 ELSE 1 END AS quantity
                FROM generate_series(0,{placed-1}) i CROSS JOIN generate_series(0,{width-1}) j
            ), headers AS (
                SELECT 'o'||i AS id, 'local' AS tenant, string_agg(sku,'+' ORDER BY j) AS sku,
                    sum(quantity)::int AS quantity FROM lines GROUP BY i
            ), balances AS (
                SELECT 'sku'||n AS id, 'local' AS tenant,
                    CASE WHEN {reject} AND n={rows-1} THEN 0 ELSE 16 END-coalesce(sum(quantity),0),
                    count(i), count(i)
                FROM generate_series(0,{rows-1}) n LEFT JOIN lines ON lines.sku='sku'||n GROUP BY n
                UNION ALL SELECT 'sku0','other',99,0,0
            )
            SELECT (SELECT count(*)={rows+1} FROM stock)
                AND NOT EXISTS (TABLE balances EXCEPT ALL TABLE stock)
                AND (SELECT count(*)={placed} FROM orders)
                AND NOT EXISTS (SELECT *, 'Submitted', 0 FROM headers EXCEPT ALL TABLE orders)
                AND (SELECT count(*)={placed*width} FROM reservations)
                AND NOT EXISTS (SELECT 'o'||i||'/'||j, 'local', sku, quantity, 0 FROM lines EXCEPT ALL TABLE reservations)
                AND (SELECT count(*)={placed} FROM outbox)
                AND NOT EXISTS (SELECT *, 'OrderPlaced', 0 FROM headers EXCEPT ALL TABLE outbox)
            """, "Incorrect wide order, stock, revision, reservation or event");
    }
}

static class RunPairs
{
    internal const int Clients = 8;
    static readonly int[] Widths = [2, 5, 6, 7, 8, 9, 10];
    static readonly string[] Arms = ["sdk", "ef", "csharp"];

    static async Task<object> Batch(NpgsqlDataSource db, BasketStore store, string arm,
        int width, bool shared, int count, int round)
    {
        await Fixture.Seed(db, width, count, shared, false);
        var inputs = Enumerable.Range(0, count).Select(i => Basket.Create(i, count, width, shared)).ToArray();
        var ticks = new long[count];
        var starts = new long[count];
        var tasks = new Task[Clients];
        long start = 0;
        async Task Place(int i)
        {
            long sent = Stopwatch.GetTimestamp();
            if (!await store.Place(inputs[i])) throw new InvalidDataException("Unexpected rejection");
            ticks[i] = Stopwatch.GetTimestamp() - sent;
            starts[i] = sent - start;
        }

        long memory = GC.GetTotalAllocatedBytes(true), cpu = CpuClock.Now();
        start = Stopwatch.GetTimestamp();
        for (int offset = 0; offset < count; offset += Clients)
        {
            for (int j = 0; j < Clients; ++j) tasks[j] = Place(offset + j);
            await Task.WhenAll(tasks);
        }
        long elapsed = Stopwatch.GetTimestamp() - start, cpuNs = CpuClock.Now() - cpu;
        long allocated = GC.GetTotalAllocatedBytes(true) - memory;
        await Fixture.VerifyWide(db, width, count, shared, false);
        return new { width, shared, arm, round, ticks, starts, elapsed, cpuNs, allocated, verified = count };
    }

    static async Task<object> Profile(NpgsqlDataSource control, NpgsqlConnectionStringBuilder options,
        string arm, int width)
    {
        const int warm = 8, count = 32;
        await using var probe = new ExchangeProbe(options.Host!, options.Port);
        var local = new NpgsqlConnectionStringBuilder(options.ConnectionString)
        {
            Host = "127.0.0.1", Port = probe.Port, MaxPoolSize = 1, SslMode = SslMode.Disable
        };
        await using var db = NpgsqlDataSource.Create(local.ConnectionString);
        var store = BasketStore.Create(db, arm, width);
        await Fixture.Seed(control, width, warm + count, false, false);
        var samples = new List<object>();
        for (int i = 0; i < warm + count; ++i)
        {
            var input = Basket.Create(i, warm + count, width, false);
            if (i >= warm) probe.Start();
            long sent = Stopwatch.GetTimestamp();
            if (!await store.Place(input, i == 0)) throw new InvalidDataException("Profile rejected");
            long elapsed = Stopwatch.GetTimestamp() - sent;
            if (i >= warm) samples.Add(new { elapsed, turns = probe.Finish() });
        }
        await Fixture.VerifyWide(control, width, warm + count, false, false);
        return new { arm, width, warm, samples };
    }

    internal static async Task Run(string[] args)
    {
        int trial = int.Parse(args[1]), count = int.Parse(args[2]), rounds = int.Parse(args[3]);
        var options = new NpgsqlConnectionStringBuilder
        {
            Host = args[0], Database = "postgres", Username = "postgres", Password = "fixture-only",
            MaxPoolSize = Clients, MaxAutoPrepare = 32, AutoPrepareMinUsages = 5
        };
        await using var db = NpgsqlDataSource.Create(options.ConnectionString);
        await Fixture.Create(db);
        var stores = new Dictionary<(string, int), BasketStore>();
        var checks = new List<object>();
        var samples = new List<object>();
        var profiles = new List<object>();
        try
        {
            foreach (int width in Widths)
            foreach (string arm in Arms)
            {
                var store = stores[(arm, width)] = BasketStore.Create(db, arm, width);
                foreach (bool reject in new[] { true, false })
                {
                    await Fixture.Seed(db, width, 1, false, reject);
                    bool placed = await store.Place(Basket.Create(0, 1, width, false), true);
                    if (placed == reject) throw new InvalidDataException("Wrong final-lock outcome");
                    await Fixture.VerifyWide(db, width, 1, false, reject);
                    checks.Add(new { arm, width, reject, placed, store.DefinitionOrder, store.TraceOrder });
                }
            }
            const int warmups = 2;
            int cases = Widths.Length * 2;
            for (int round = -warmups; round < rounds; ++round)
            for (int step = 0; step < cases; ++step)
            {
                int index = (round + trial + step + cases) % cases;
                int width = Widths[index / 2];
                bool shared = index % 2 == 1;
                // All six permutations of the three implementations in each six-round block.
                for (int j = 0; j < Arms.Length; ++j)
                {
                    int direction = round % 2 == 0 ? 1 : -1;
                    string arm = Arms[(round + trial + index + direction * j + 6) % Arms.Length];
                    var row = await Batch(db, stores[(arm, width)], arm, width, shared, count, round);
                    if (round >= 0) samples.Add(row);
                }
            }
            // The diagnostic runs last so its relay and single-connection pool cannot affect timing.
            foreach (int width in Widths)
            foreach (string arm in Arms)
                profiles.Add(await Profile(db, options, arm, width));
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                trial, count, rounds, warmups, clients = Clients, frequency = Stopwatch.Frequency,
                strategies = new { sdk = "Ordered", ef = "EF Core", csharp = "Npgsql" },
                checks, samples, profiles
            }));
        }
        catch (InvalidDataException failure)
        {
            Console.WriteLine(JsonSerializer.Serialize(new { failure = failure.Message }));
        }
    }
}
