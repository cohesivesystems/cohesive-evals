using System.Diagnostics;
using System.Text.Json;
using Cohesive.Processes.Execution;
using Npgsql;

static partial class Fixture
{
    // Derive expected rows from lane numbers, independently of the placement payloads.
    internal static Task VerifyPairs(NpgsqlDataSource db, int pairs, int stock, int[] ids, bool emptySecond = false)
    {
        var selected = string.Join(',', ids);
        return Require(db, $"""
            WITH requests AS (
                SELECT 'o'||i AS id, 2*((i%8)/{8/pairs}) AS k FROM unnest(ARRAY[{selected}]::int[]) i
            ), headers AS (
                SELECT id, 'local' AS tenant, 'sku'||k||'+sku'||(k+1) AS sku, 2 AS quantity FROM requests
            ), lines AS (
                SELECT id||'/'||j AS id, 'local' AS tenant, 'sku'||(k+j) AS sku, 1 AS quantity, 0 AS v
                FROM requests CROSS JOIN generate_series(0,1) j
            ), balances AS (
                SELECT 'sku'||n AS id, 'local' AS tenant,
                    CASE WHEN n=1 THEN {(emptySecond ? 0 : stock)} ELSE {stock} END-count(lines.id),
                    count(lines.id), count(lines.id)
                FROM generate_series(0,{2*pairs-1}) n LEFT JOIN lines ON lines.sku='sku'||n GROUP BY n
                UNION ALL SELECT 'sku0','other',99,0,0
            )
            SELECT (SELECT count(*)={2*pairs+1} FROM stock)
                AND NOT EXISTS (TABLE balances EXCEPT ALL TABLE stock)
                AND (SELECT count(*)={ids.Length} FROM orders)
                AND NOT EXISTS (SELECT *, 'Submitted', 0 FROM headers EXCEPT ALL TABLE orders)
                AND (SELECT count(*)={2*ids.Length} FROM reservations)
                AND NOT EXISTS (TABLE lines EXCEPT ALL TABLE reservations)
                AND (SELECT count(*)={ids.Length} FROM outbox)
                AND NOT EXISTS (SELECT *, 'OrderPlaced', 0 FROM headers EXCEPT ALL TABLE outbox)
            """, "Unexpected stock, version, order, reservation or outbox row");
    }

    internal static Task EmptySecond(NpgsqlDataSource db) =>
        Execute(db, "UPDATE stock SET available=0 WHERE tenant='local' AND id='sku1'");
}

static class RunPairs
{
    const int Clients = 8;
    static Basket Input(int i, int pairs, bool reverse)
    {
        int k = 2 * (i % Clients / (Clients / pairs));
        string id = $"o{i}", low = $"sku{k}", high = $"sku{k+1}";
        return new(new(id, low + "+" + high, 2, 0), new(id + "/0", low, 1, 0),
            new(id + "/1", high, 1, 0), reverse ? high : low, reverse ? low : high);
    }

    static PostgresException? Deadlock(Exception? error)
    {
        while (error != null)
        {
            if (error is PostgresException pg)
                return pg.SqlState == PostgresErrorCodes.DeadlockDetected ? pg : null;
            error = error.InnerException;
        }
        return null;
    }

    // Only an explicitly aborted transaction is eligible. No retries of ambiguous commits.
    static async Task<string?> First(PairStore store, Basket input)
    {
        try
        {
            if (!await store.Place(input, 0)) throw new InvalidDataException("Unexpected rejection");
            return null;
        }
        catch (Exception error) when (Deadlock(error) != null)
        {
            if (store is SdkPair && error is not EphemeralProcessExecutionException
                { Evidence.CompletedOperations.Count: 1, Evidence.InterruptedOperation: not null })
                throw new InvalidDataException("Missing interrupted second transition", error);
            return Deadlock(error)!.SqlState;
        }
    }

    static async Task<object> Check(NpgsqlDataSource db, PairStore store)
    {
        var forward = Input(0, 4, false);
        var reverse = Input(1, 4, true);
        var observed = new List<string>();
        store.OnLock = key => { observed.Add(key); return Task.CompletedTask; };
        await Fixture.Reset(db, 8, 2);
        if (!await store.Place(reverse.Ordered(), 0) || !observed.SequenceEqual(store is SdkPair
            ? new[] { "sku0", "sku1", "o1", "o1/0", "o1/1", "o1" } : new[] { "sku0", "sku1" }))
            throw new InvalidDataException("Unordered canonical locks: " + string.Join(',', observed));
        await Fixture.VerifyPairs(db, 4, 2, [1]);
        var canonical = observed.Take(2).ToArray();
        observed.Clear();
        await Fixture.Reset(db, 8, 2);
        await Fixture.EmptySecond(db);
        if (await store.Place(forward, 0)) throw new InvalidDataException("Accepted unavailable second SKU");
        await Fixture.VerifyPairs(db, 4, 2, [], true);

        // Hold two different first locks before either transaction may request the second.
        await Fixture.Reset(db, 8, 2);
        var gate = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var held = new List<string>();
        store.OnLock = key =>
        {
            lock (held)
            {
                if (held.Count == 2) return Task.CompletedTask;
                held.Add(key);
                if (held.Count == 2) gate.SetResult();
                return gate.Task.WaitAsync(TimeSpan.FromSeconds(5));
            }
        };
        var states = await Task.WhenAll(First(store, forward), First(store, reverse));
        store.OnLock = null;
        if (!held.Order().SequenceEqual(["sku0", "sku1"]) || states.Count(x => x != null) != 1)
            throw new InvalidDataException("Expected one deadlock victim");
        int victim = Array.FindIndex(states, x => x != null);
        await Fixture.VerifyPairs(db, 4, 2, [1-victim]);
        observed.Clear();
        store.OnLock = key => { observed.Add(key); return Task.CompletedTask; };
        var retry = (victim == 0 ? forward : reverse).Ordered();
        if (!await store.Place(retry, 1)) throw new InvalidDataException("Retry rejected");
        await Fixture.VerifyPairs(db, 4, 2, [0, 1]);
        store.OnLock = null;
        var retryLocks = observed.Take(2).ToArray();
        if (!retryLocks.SequenceEqual(canonical)) throw new InvalidDataException("Unordered retry");
        return new { canonical, held, states, victim, retryLocks, beforeRetry = 1-victim, afterRetry = new[] { 0, 1 },
            insufficientRolledBack = true };
    }

    static async Task<object> Batch(NpgsqlDataSource db, PairStore store, string arm,
        string scenario, int trial, int round, int count)
    {
        int pairs = scenario == "disjoint" ? 8 : 4;
        await Fixture.Reset(db, pairs*2, count);
        var ids = Enumerable.Range(0, count).ToArray();
        var requests = ids.Select(i => Input(i, pairs, (i+round+trial)%2 != 0)).ToArray();
        if (scenario != "opposed") requests = requests.Select(x => x.Ordered()).ToArray();
        var ticks = new long[count];
        var states = new string?[count];
        var retries = new int[count];
        async Task Place(int i)
        {
            long start = Stopwatch.GetTimestamp();
            var input = requests[i];
            states[i] = await First(store, input);
            if (states[i] != null)
            {
                retries[i]++;
                if (!await store.Place(input.Ordered(), 1)) throw new InvalidDataException("Failed retry");
            }
            ticks[i] = Stopwatch.GetTimestamp()-start;
        }

        // One adjacent pair of contenders per shared basket. No barrier inside timed transactions.
        var wave = new Task[Clients];
        long memory = GC.GetTotalAllocatedBytes(true), cpu = CpuClock.Now(), start = Stopwatch.GetTimestamp();
        for (int offset = 0; offset < count; offset += Clients)
        {
            for (int j = 0; j < Clients; ++j) wave[j] = Place(offset+j);
            await Task.WhenAll(wave);
        }
        long elapsed = Stopwatch.GetTimestamp()-start, cpuNs = CpuClock.Now()-cpu;
        long allocated = GC.GetTotalAllocatedBytes(true)-memory;
        await Fixture.VerifyPairs(db, pairs, count, ids);
        return new { arm, scenario, round, pairs, elapsed, cpuNs, allocated, ticks, states, retries,
            first = requests.Select(x => x.First), second = requests.Select(x => x.Second), verified = count };
    }

    internal static async Task Run(string[] args)
    {
        var trial = int.Parse(args[1]);
        var count = int.Parse(args[2]);
        var rounds = int.Parse(args[3]);
        var options = new NpgsqlConnectionStringBuilder
        {
            Host = args[0], Database = "postgres", Username = "postgres", Password = "fixture-only",
            MaxPoolSize = Clients, MaxAutoPrepare = 32, AutoPrepareMinUsages = 5,
            Options = "-c deadlock_timeout=10ms"
        };
        await using var db = NpgsqlDataSource.Create(options.ConnectionString);
        await Fixture.Create(db);
        await using var show = db.CreateCommand("SHOW deadlock_timeout");
        var timeout = (string?)await show.ExecuteScalarAsync();
        if (timeout != "10ms") throw new InvalidOperationException("Wrong deadlock timeout");
        var stores = new Dictionary<string, PairStore>
        {
            ["sdk"] = new SdkPair(db), ["ef"] = new EfPair(db), ["csharp"] = new RawPair(db)
        };
        try
        {
            var checks = new Dictionary<string, object>();
            foreach (var (arm, store) in stores) checks.Add(arm, await Check(db, store));
            var samples = new List<object>();
            string[] scenarios = ["disjoint", "ordered", "opposed"];
            var arms = stores.Keys.ToArray();
            const int warmups = 2;
            for (int round = -warmups; round < rounds; ++round)
            for (int step = 0; step < scenarios.Length; ++step)
            {
                int index = (round+3+trial+step)%3;
                for (int j = 0; j < arms.Length; ++j)
                {
                    var arm = arms[(round+3+trial+index+j)%3];
                    var row = await Batch(db, stores[arm], arm, scenarios[index], trial, round, count);
                    if (round >= 0) samples.Add(row);
                }
            }
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                trial, count, rounds, warmups, timeout, checks, frequency = Stopwatch.Frequency,
                strategies = new { sdk = "Atomic", ef = "EF Core", csharp = "Npgsql" }, samples
            }));
        }
        catch (InvalidDataException failure)
        {
            Console.WriteLine(JsonSerializer.Serialize(new { failure = failure.Message }));
        }
    }
}
