using System.Diagnostics;
using System.Text.Json;
using Npgsql;

// Isolate the additional async dispatch and reply with the same prepared SQL,
// bound values and transaction. Both schedules roll back after draining every result.
static class WriteDispatch
{
    static NpgsqlBatchCommand Statement(string sql, params object[] values)
    {
        var cmd = new NpgsqlBatchCommand(sql);
        foreach (var value in values) cmd.Parameters.AddWithValue(value);
        return cmd;
    }

    static IEnumerable<NpgsqlBatchCommand> Writes(Basket basket)
    {
        var header = basket.Header;
        yield return Statement("""
            WITH changed AS (UPDATE stock SET available=available-$2, revision=1, observation_version=1
              WHERE tenant='local' AND id=$1 AND observation_version=0 RETURNING 1)
            SELECT 1 OFFSET (SELECT CASE count(*) WHEN 1 THEN 0 ELSE -1 END FROM changed)
            """, basket.Lines[^1].Sku, basket.Lines[^1].Quantity);
        yield return Statement("INSERT INTO orders VALUES ($1,'local',$2,$3,'Submitted',0) RETURNING 1",
            header.Id, header.Sku, header.Quantity);
        foreach (var line in basket.Lines)
            yield return Statement("INSERT INTO reservations VALUES ($1,'local',$2,$3,0) RETURNING 1",
                line.Id, line.Sku, line.Quantity);
        yield return Statement("INSERT INTO outbox VALUES ($1,'local',$2,$3,'OrderPlaced',0) RETURNING 1",
            header.Id, header.Sku, header.Quantity);
    }

    static NpgsqlBatch Batch(NpgsqlConnection connection, IEnumerable<NpgsqlBatchCommand> commands)
    {
        var batch = new NpgsqlBatch(connection) { EnableErrorBarriers = false };
        foreach (var statement in commands) batch.BatchCommands.Add(statement);
        return batch;
    }

    static async Task<long> Time(NpgsqlCommand acquire, NpgsqlBatch[] batches)
    {
        await using var tx = await acquire.Connection!.BeginTransactionAsync();
        if (await acquire.ExecuteScalarAsync() is not 16) throw new InvalidDataException("Missing final lock");
        long start = Stopwatch.GetTimestamp();
        foreach (var batch in batches)
        {
            await using var reader = await batch.ExecuteReaderAsync();
            int seen = 0;
            do
            {
                if (!await reader.ReadAsync() || reader.GetInt32(0) != 1)
                    throw new InvalidDataException("Missing write result");
                seen++;
            } while (await reader.NextResultAsync());
            if (seen != batch.BatchCommands.Count) throw new InvalidDataException("Incomplete command batch");
        }
        long elapsed = Stopwatch.GetTimestamp() - start;
        await tx.RollbackAsync();
        return elapsed;
    }

    internal static async Task Run(string[] args)
    {
        int trial = int.Parse(args[1]), count = int.Parse(args[2]);
        const int warm = 32;
        await using var db = NpgsqlDataSource.Create(
            $"Host={args[0]};Database=postgres;Username=postgres;Password=fixture-only");
        await Fixture.Create(db);
        await using var connection = await db.OpenConnectionAsync();
        var samples = new List<object>();
        foreach (int width in trial % 2 == 0 ? new[] { 15, 16 } : new[] { 16, 15 })
        {
            await Fixture.Reset(db, width, 16);
            var input = Basket.Create(0, 1, width, false);
            await using var acquire = new NpgsqlCommand(
                "SELECT available FROM stock WHERE tenant='local' AND id=$1 FOR UPDATE", connection);
            acquire.Parameters.AddWithValue(input.Lines[^1].Sku);
            await using var single = Batch(connection, Writes(input));
            // First dispatch includes the fence and 16 inserts.
            await using var first = Batch(connection, Writes(input).Take(17));
            await using var last = Batch(connection, Writes(input).Skip(17));
            NpgsqlBatch[] together = [single], split = [first, last];
            await single.PrepareAsync();
            await first.PrepareAsync();
            await last.PrepareAsync();
            for (int i = -warm; i < count; ++i)
            {
                bool splitFirst = (trial + i) % 2 == 0;
                long a = await Time(acquire, splitFirst ? split : together);
                long b = await Time(acquire, splitFirst ? together : split);
                if (i >= 0) samples.Add(new { width, i, splitFirst, a, b });
            }
        }
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            trial, count, warm, frequency = Stopwatch.Frequency, samples,
            strategies = new { together = "single dispatch", split = "after 16 inserts" }
        }));
    }
}
