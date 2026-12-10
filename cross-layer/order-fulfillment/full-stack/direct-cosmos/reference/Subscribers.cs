using System.Text.Json;
using System.Text.Json.Serialization;
using Confluent.Kafka;

namespace Fulfillment.Application;

public sealed record Image(string Id, [property:JsonPropertyName("order_id")] string OrderId);
public sealed record Delivery(long EventId, Image PreviousLine, Image CurrentLine, string[] Locations);

public sealed class Publisher(Documents documents, SearchTarget target)
{
    readonly SemaphoreSlim serial = new(1);
    public async Task Refresh(IEnumerable<string> locations, CancellationToken ct)
    {
        await serial.WaitAsync(ct);
        try
        {
            foreach (var location in locations.Distinct(StringComparer.Ordinal))
            {
                var snapshot = await documents.Load(location, ct);
                var page = Pages.Compute(location, snapshot);
                var current = await target.Read(location, ct);
                if (current is null || !current.Items.SequenceEqual(page))
                    await target.Write(location, page, ct);
            }
        }
        finally { serial.Release(); }
    }
}

public sealed class Subscriber(string group, Func<Delivery,CancellationToken,Task> apply) : BackgroundService
{
    volatile bool paused;
    public void Pause(bool value) => paused = value;

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        using var consumer = new ConsumerBuilder<string,string>(new ConsumerConfig
        {
            BootstrapServers = "127.0.0.1:9092", GroupId = group,
            EnableAutoCommit = false, EnableAutoOffsetStore = false,
            AutoOffsetReset = AutoOffsetReset.Earliest, SessionTimeoutMs = 6000, HeartbeatIntervalMs = 1000
        }).Build();
        consumer.Subscribe("warehouse-reservations");
        try
        {
            while (!ct.IsCancellationRequested)
            {
                var record = consumer.Consume(ct);
                var delivery = JsonSerializer.Deserialize<Delivery>(record.Message.Value, JsonSerializerOptions.Web)
                    ?? throw new InvalidDataException("Missing delivery.");
                if (record.Message.Key != delivery.CurrentLine.Id) throw new InvalidDataException("Wrong line key.");
                while (paused) await Task.Delay(30, ct);
                await apply(delivery, ct);
                consumer.Commit(record);
            }
        }
        finally { consumer.Close(); }
    }
}

public sealed class Consumers(Publisher publisher, Documents documents)
{
    public Subscriber Search { get; } = new("warehouse-search", (item, ct) => publisher.Refresh(item.Locations, ct));
    public Subscriber Reviews { get; } = new("fulfillment-reviews", documents.Record);
}
