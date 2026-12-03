using System.Net;
using System.Text.Json;
using Confluent.Kafka;
using Microsoft.Azure.Cosmos;
using Npgsql;

namespace Fulfillment.Application;

// Only committed immutable event documents are part of the organizational feed.
public sealed record WarehouseDocument(string Kind, JsonElement Body);

public sealed class CosmosRelay(NpgsqlDataSource database, CosmosClient source) : BackgroundService
{
    public static CosmosClient Connect() => new("https://localhost:59841",
        "C2y6yDjf5/R+ob0N8A7Cgv30VRDJIWEHLM+4QDU5DE2nQ9nDuVTqobD4b8mGGyPMbIZnqyMsEcaGQy67XIw/Jw==",
        new CosmosClientOptions
        {
            ConnectionMode = ConnectionMode.Gateway, LimitToEndpoint = true,
            UseSystemTextJsonSerializerWithOptions = new(JsonSerializerDefaults.Web),
            HttpClientFactory = () => new HttpClient(new HttpClientHandler {
                ServerCertificateCustomValidationCallback = (request, _, _, errors) =>
                    errors == System.Net.Security.SslPolicyErrors.None || request.RequestUri?.IsLoopback == true })
        });

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        var container = source.GetContainer("warehouse","dispatch");
        await using var read = database.CreateCommand("SELECT continuation FROM cosmos_relay_position WHERE singleton");
        var prior = await read.ExecuteScalarAsync(ct) as string;
        using var feed = container.GetChangeFeedIterator<WarehouseDocument>(
            prior is null ? ChangeFeedStartFrom.Beginning() : ChangeFeedStartFrom.ContinuationToken(prior),
            ChangeFeedMode.Incremental, new ChangeFeedRequestOptions { PageSizeHint = 250 });
        using var producer = new ProducerBuilder<string,string>(new ProducerConfig
            { BootstrapServers = WarehouseTransport.Bootstrap, Acks = Acks.All, EnableIdempotence = true }).Build();
        while (!ct.IsCancellationRequested)
        {
            var page = await feed.ReadNextAsync(ct);
            if (page.StatusCode == HttpStatusCode.NotModified)
            {
                await Task.Delay(75, ct);
                continue;
            }
            foreach (var document in page.Where(d => d.Kind == "event"))
            {
                var item = document.Body.Deserialize<LineDelivery>(LineDelivery.Json)!;
                await using var check = database.CreateCommand("SELECT EXISTS(SELECT FROM broker_published WHERE event_id=$1)");
                check.Parameters.AddWithValue(item.EventId);
                if (await check.ExecuteScalarAsync(ct) is true) continue;
                var ack = await producer.ProduceAsync(WarehouseTransport.Topic,
                    new() { Key=item.Key, Value=document.Body.GetRawText() }, ct);
                if (ack.Status != PersistenceStatus.Persisted) throw new IOException("Source delivery was not acknowledged.");
                // A crash after the broker acknowledgement leaves the delivery eligible for replay.
                await using var connection = await database.OpenConnectionAsync(ct);
                await using var transaction = await connection.BeginTransactionAsync(ct);
                await using var mark = new NpgsqlCommand(
                    "INSERT INTO broker_published VALUES($1) ON CONFLICT DO NOTHING", connection, transaction);
                mark.Parameters.AddWithValue(item.EventId);
                await mark.ExecuteNonQueryAsync(ct);
                await transaction.CommitAsync(ct);
            }
            await using var advance=database.CreateCommand("""
                INSERT INTO cosmos_relay_position(singleton,continuation) VALUES(true,$1)
                ON CONFLICT(singleton) DO UPDATE SET continuation=excluded.continuation
                """);
            advance.Parameters.AddWithValue(page.ContinuationToken);
            await advance.ExecuteNonQueryAsync(ct);
        }
    }
}
