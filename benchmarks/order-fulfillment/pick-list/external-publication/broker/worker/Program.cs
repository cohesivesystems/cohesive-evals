using Confluent.Kafka;
using Npgsql;
using System.Text.Json;

var mode = args.Single();
string Get(string name) => Environment.GetEnvironmentVariable(name)
    ?? throw new InvalidOperationException($"Missing {name}");
var broker = Get("Broker");
var topic = Get("Topic");
await using var db = NpgsqlDataSource.Create(Get("Database"));
if (mode == "relay")
{
    // This workload has one relay. Holding the row lock through the acknowledgment makes
    // an interrupted publish eligible for retry, including late commits with smaller ordinals.
    using var producer = new ProducerBuilder<string, string>(new ProducerConfig
    {
        BootstrapServers = broker, Acks = Acks.All, EnableIdempotence = true
    }).Build();
    while (true)
    {
        await using var conn = await db.OpenConnectionAsync();
        await using var tx = await conn.BeginTransactionAsync();
        await using var next = new NpgsqlCommand("""
            SELECT event_id,body::text FROM warehouse_events WHERE NOT published ORDER BY ordinal LIMIT 1 FOR UPDATE
            """, conn, tx);
        Guid id;
        string body;
        await using (var row = await next.ExecuteReaderAsync())
        {
            if (!await row.ReadAsync())
            {
                await row.DisposeAsync();
                await tx.RollbackAsync();
                await Task.Delay(50);
                continue;
            }
            id = row.GetGuid(0);
            body = row.GetString(1);
        }
        var receipt = await producer.ProduceAsync(topic, new() { Key = id.ToString(), Value = body });
        if (receipt.Status != PersistenceStatus.Persisted) throw new IOException("Broker did not acknowledge persistence.");
        if (Environment.GetEnvironmentVariable("TestPauseAfterAck") == "true")
        {
            Console.WriteLine($"ack-before-commit {id} {receipt.Offset}");
            await Task.Delay(Timeout.Infinite);
        }
        await using var ack = new NpgsqlCommand("UPDATE warehouse_events SET published=true WHERE event_id=$1",conn,tx);
        ack.Parameters.AddWithValue(id);
        await ack.ExecuteNonQueryAsync();
        await tx.CommitAsync();
    }
}
if (mode is not ("workflow" or "indexing")) throw new ArgumentException("Unknown subscriber");
var reservations = new ReservationReplica();
await using (var setup = db.CreateCommand("""
    CREATE TABLE IF NOT EXISTS warehouse_inbox(event_id uuid PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS warehouse_fence(n int PRIMARY KEY);
    """))
    await setup.ExecuteNonQueryAsync();
using var consumer = new ConsumerBuilder<string,string>(new ConsumerConfig
{
    BootstrapServers = broker, GroupId = mode, AutoOffsetReset = AutoOffsetReset.Earliest,
    EnableAutoCommit = false, EnableAutoOffsetStore = false, SessionTimeoutMs = 6000, HeartbeatIntervalMs = 1000
}).Build();
consumer.Subscribe(topic);
while (true)
{
    var record = consumer.Consume();
    var id = Guid.Parse(record.Message.Key);
    using var json = JsonDocument.Parse(record.Message.Value);
    var body = json.RootElement;
    await using var conn = await db.OpenConnectionAsync();
    await using var tx = await conn.BeginTransactionAsync();
    await using var claim = new NpgsqlCommand("INSERT INTO warehouse_inbox VALUES($1) ON CONFLICT DO NOTHING",conn,tx);
    claim.Parameters.AddWithValue(id);
    if (await claim.ExecuteNonQueryAsync() == 1)
    {
        if (body.GetProperty("kind").GetString() == "fence")
        {
            await using var mark = new NpgsqlCommand("INSERT INTO warehouse_fence VALUES($1)",conn,tx);
            mark.Parameters.AddWithValue(body.GetProperty("n").GetInt32());
            await mark.ExecuteNonQueryAsync();
        }
        else
        {
            var change = body.Deserialize<LineChange>(Wire.Json)
                ?? throw new InvalidDataException("Missing reservation change.");
            await reservations.ApplyAsync(tx, change);
        }
    }
    await tx.CommitAsync();
    consumer.Commit(record);
}

internal sealed record LineImage(string Id, string OrderId, string Sku, int Quantity);
internal sealed record LineChange(LineImage? Before, LineImage? After)
{
    public string DeletedId => Before?.Id ?? throw new InvalidDataException("Delete requires a before image.");
}
internal static class Wire
{
    internal static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
}
