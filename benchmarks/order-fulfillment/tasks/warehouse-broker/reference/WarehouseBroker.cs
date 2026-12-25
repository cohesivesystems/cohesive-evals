using System.Text.Json;
using System.Text.Json.Serialization;
using Confluent.Kafka;
using Npgsql;
using NpgsqlTypes;

namespace Fulfillment.Application;

public sealed record LineDelivery(long EventId, JsonElement? PreviousLine, JsonElement? CurrentLine, string[] Locations)
{
    internal static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    internal string Key => (CurrentLine ?? PreviousLine)!.Value.GetProperty("id").GetString()!;
}

public sealed class WarehouseRelay(NpgsqlDataSource database) : BackgroundService
{
    internal const string Topic = "warehouse-reservations";
    internal const string Bootstrap = "127.0.0.1:9092";

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        using var producer = new ProducerBuilder<string,string>(new ProducerConfig
        {
            BootstrapServers = Bootstrap, Acks = Acks.All, EnableIdempotence = true
        }).Build();
        while (!ct.IsCancellationRequested)
        {
            await using var connection = await database.OpenConnectionAsync(ct);
            await using var transaction = await connection.BeginTransactionAsync(ct);
            await using var next = new NpgsqlCommand("""
                SELECT e.event_id,e.previous_line,e.current_line,e.locations
                FROM warehouse_line_events e WHERE NOT EXISTS
                    (SELECT FROM broker_published r WHERE r.event_id=e.event_id)
                ORDER BY e.event_id LIMIT 1 FOR UPDATE OF e
                """, connection, transaction);
            LineDelivery? delivery;
            await using (var row = await next.ExecuteReaderAsync(ct))
            {
                delivery = await row.ReadAsync(ct) ? new(row.GetInt64(0), Image(row,1), Image(row,2),
                    row.GetFieldValue<string[]>(3)) : null;
            }
            if (delivery is null)
            {
                await transaction.RollbackAsync(ct);
                await Task.Delay(60,ct);
                continue;
            }
            var ack = await producer.ProduceAsync(Topic, new() {Key=delivery.Key,
                Value=JsonSerializer.Serialize(delivery,LineDelivery.Json)},ct);
            if (ack.Status != PersistenceStatus.Persisted) throw new IOException("Broker persistence unconfirmed.");
            await using var mark = new NpgsqlCommand("INSERT INTO broker_published VALUES($1)",connection,transaction);
            mark.Parameters.AddWithValue(delivery.EventId);
            await mark.ExecuteNonQueryAsync(ct);
            await transaction.CommitAsync(ct);
        }
    }

    static JsonElement? Image(NpgsqlDataReader row, int index) =>
        row.IsDBNull(index) ? null : JsonSerializer.Deserialize<JsonElement>(row.GetString(index));
}

public sealed class BrokerSubscriber(NpgsqlDataSource database, string group) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        using var consumer = new ConsumerBuilder<string,string>(new ConsumerConfig
        {
            BootstrapServers = WarehouseRelay.Bootstrap, GroupId = group, AutoOffsetReset = AutoOffsetReset.Earliest,
            EnableAutoCommit = false, EnableAutoOffsetStore = false, SessionTimeoutMs = 6000, HeartbeatIntervalMs = 1000
        }).Build();
        consumer.Subscribe(WarehouseRelay.Topic);
        try
        {
            while (!ct.IsCancellationRequested)
            {
                var record = consumer.Consume(ct);
                var item = JsonSerializer.Deserialize<LineDelivery>(record.Message.Value,LineDelivery.Json)
                    ?? throw new InvalidDataException("Missing line event.");
                if (item.Key != record.Message.Key) throw new InvalidDataException("Line identity mismatch.");
                await using var command = database.CreateCommand(group == "warehouse-search" ? Index : Review);
                command.Parameters.AddWithValue(item.EventId);
                if (group == "warehouse-search") command.Parameters.AddWithValue(item.Locations);
                else
                {
                    command.Parameters.Add(new NpgsqlParameter { NpgsqlDbType=NpgsqlDbType.Jsonb, Value=(object?)item.PreviousLine?.GetRawText() ?? DBNull.Value });
                    command.Parameters.Add(new NpgsqlParameter { NpgsqlDbType=NpgsqlDbType.Jsonb, Value=(object?)item.CurrentLine?.GetRawText() ?? DBNull.Value });
                }
                await command.ExecuteNonQueryAsync(ct);
                consumer.Commit(record);
            }
        }
        finally { consumer.Close(); }
    }

    const string Index = """
        WITH received AS (INSERT INTO broker_index_receipts VALUES($1) ON CONFLICT DO NOTHING RETURNING event_id)
        INSERT INTO pick_dirty SELECT DISTINCT location FROM received,unnest($2::text[]) AS location
        ORDER BY location ON CONFLICT(location) DO UPDATE SET location=excluded.location
        """;
    const string Review = "INSERT INTO broker_review_events VALUES($1,$2,$3) ON CONFLICT DO NOTHING";
}
