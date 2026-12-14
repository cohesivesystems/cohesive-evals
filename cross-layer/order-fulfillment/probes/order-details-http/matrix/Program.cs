using System.Diagnostics;
using System.Text.Json;
using Npgsql;

int trial = int.Parse(args[1]);
int count = int.Parse(args[2]);
int rounds = int.Parse(args[3]);
var connection = new NpgsqlConnectionStringBuilder
{
    Host = args[0], Database = "postgres", Username = "postgres", Password = "fixture-only",
    MaxPoolSize = 1, MaxAutoPrepare = 32, AutoPrepareMinUsages = 5
};
await using var db = NpgsqlDataSource.Create(connection.ConnectionString);
await using (var setup = db.CreateCommand("""
    CREATE TABLE orders(id text, tenant text, number integer, PRIMARY KEY(tenant,id), UNIQUE(number));
    CREATE TABLE lines(id text, tenant text, order_id text, units integer, PRIMARY KEY(tenant,id));
    CREATE TABLE notes(id text, tenant text, order_id text, PRIMARY KEY(tenant,id));
    CREATE TABLE bins(id text, tenant text, order_id text, line_id text, PRIMARY KEY(tenant,id));
    CREATE TABLE stock(id text, tenant text, units integer, observation_version bigint NOT NULL, PRIMARY KEY(tenant,id));
    INSERT INTO orders SELECT 'o'||n,'local',n FROM generate_series(1,1024) n;
    INSERT INTO orders VALUES ('o1','other',1025);
    INSERT INTO lines SELECT 'l'||n,'local','o1',n*3 FROM generate_series(8,1,-1) n;
    INSERT INTO notes SELECT 'n'||n,'local','o1' FROM generate_series(3,1,-1) n;
    INSERT INTO notes VALUES ('only','local','o2');
    INSERT INTO bins SELECT 'b'||i||'-'||n,'local','o1','l'||i
        FROM generate_series(7,1,-1) i,generate_series(2,1,-1) n;
    ANALYZE;
    """)) await setup.ExecuteNonQueryAsync();

try
{
    var reads = new Reads(db);
    var writes = new Writes(db, reads);
    var items = Enumerable.Range(1, 8).Select(i => new Item($"l{i}", i*3)).ToArray();
    Comment[] notes = [new("n1"), new("n2"), new("n3")];
    var details = new Detail("o1", items, notes);
    var nested = new Packed("o1", items.Select((item, i) =>
        new Pick(item, i == 7 ? [] : [$"b{i+1}-1", $"b{i+1}-2"])).ToArray(), notes);
    var observations = new List<object>();
    var version = "";
    await using (var c = await db.OpenConnectionAsync()) version = c.PostgreSqlVersion.ToString();

    static void Check<T>(T value, T expected, string name)
    {
        if (JsonSerializer.Serialize(value) != JsonSerializer.Serialize(expected))
            throw new InvalidDataException($"Incorrect {name}: {JsonSerializer.Serialize(value)}");
    }

    foreach (var sdk in new[] { false, true })
    {
        Check(await reads.Details(sdk, "missing"), null, "missing");
        Check(await reads.Details(sdk, "o3"), new Detail("o3", [], []), "empty");
        await writes.CheckRollback(sdk);
    }

    // Exercise every path before measuring any of them. Vary the starting case
    // across both rounds and processes to spread JIT and checkpoint costs.
    const int warmups = 6;
    string[] cases = ["basket", "siblings", "optional", "nested", "page", "insert", "update", "transaction", "optimistic"];
    for (int round = -warmups; round < rounds; round++)
    {
        for (int position = 0; position < cases.Length; position++)
        {
            string name = cases[(position + trial * 3 + round + cases.Length) % cases.Length];
            foreach (bool sdk in new[] { (round + trial) % 2 == 0, (round + trial) % 2 != 0 })
            {
                switch (name)
                {
                    case "basket":
                        await Measure(i => reads.BasketById(sdk, "o1"), i => new Basket("o1", items));
                        break;
                    case "siblings":
                        await Measure(i => reads.Details(sdk, "o1"), i => details);
                        break;
                    case "optional":
                        await Measure(i => reads.Details(sdk, "o2"), i => new Detail("o2", [], [new("only")]));
                        break;
                    case "nested":
                        await Measure(i => reads.PackedOrder(sdk, "o1"), i => nested);
                        break;
                    case "page":
                        // Include the last partial page and a cursor just past the end.
                        int Cursor(int i) => (i % 4) switch { 0 => 0, 1 => 512, 2 => 1021, _ => 1024 };
                        await Measure(i => reads.Page(sdk, Cursor(i)), i => Enumerable.Range(Cursor(i)+1,
                            Math.Min(8,1024-Cursor(i))).Select(j => new Header($"o{j}","local",j)).ToArray());
                        break;
                    default:
                        await writes.Reset();
                        var tokens = await Measure<string>(i => writes.Write(sdk, name, i), null);
                        if (tokens.Distinct().Count() != count || tokens.Any(t => !uint.TryParse(t, out _)))
                            throw new InvalidDataException($"Invalid {name} concurrency tokens");
                        await writes.Verify(name, count, tokens[^1]);
                        break;
                }

                async Task<T[]> Measure<T>(Func<int, Task<T>> operation, Func<int, T>? expected)
                {
                    var results = new T[count];
                    var ticks = new long[count];
                    long before = GC.GetTotalAllocatedBytes(true);
                    for (int i = 0; i < count; i++)
                    {
                        long start = Stopwatch.GetTimestamp();
                        results[i] = await operation(i + 1);
                        ticks[i] = Stopwatch.GetTimestamp() - start;
                    }
                    long allocated = GC.GetTotalAllocatedBytes(true) - before;
                    if (expected != null)
                        for (int i = 0; i < count; i++) Check(results[i], expected(i + 1), name);
                    if (round >= 0)
                        observations.Add(new { name, round, reader = sdk ? "sdk" : "csharp", ticks, allocated });
                    return results;
                }
            }
        }
    }
    Console.WriteLine(JsonSerializer.Serialize(new
    {
        trial, count, rounds, warmups, version, frequency = Stopwatch.Frequency, strategies = reads.Strategies,
        checks = new[] { "missing", "empty", "stale-rollback" }, observations
    }));
}
catch (InvalidDataException failure)
{
    Console.WriteLine(JsonSerializer.Serialize(new { failure = failure.Message }));
}
