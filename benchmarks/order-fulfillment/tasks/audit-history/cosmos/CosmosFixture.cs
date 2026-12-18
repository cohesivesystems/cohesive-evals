using Cohesive.Adapters.Cosmos;
using Cohesive.Prelude;
using Cohesive.Storage;
using Microsoft.Azure.Cosmos;
using Npgsql;

namespace Fulfillment.Application;

// Evaluator-only emulator bootstrap. Copy the actual opening rows with audit disabled.
static class CosmosFixture
{
    const string Database = "qualification";
    const string Pointer = "/tmp/order-container";
    const string Scope = FulfillmentStoragePolicy.LocalPartition;

    public static CosmosClient Connect() => new("https://localhost:59841",
        "C2y6yDjf5/R+ob0N8A7Cgv30VRDJIWEHLM+4QDU5DE2nQ9nDuVTqobD4b8mGGyPMbIZnqyMsEcaGQy67XIw/Jw==",
        new CosmosClientOptions
        {
            ConnectionMode = ConnectionMode.Gateway, LimitToEndpoint = true,
            Serializer = new CosmosSystemTextJsonSerializer(),
            HttpClientFactory = () => new HttpClient(new HttpClientHandler
            {
                ServerCertificateCustomValidationCallback = (request, _, _, errors) =>
                    errors == System.Net.Security.SslPolicyErrors.None || request.RequestUri?.IsLoopback == true
            })
        });

    public static Container Current(CosmosClient client) => client.GetContainer(Database, File.ReadAllText(Pointer));

    public static async Task Import(string source)
    {
        using var client = Connect();
        var database = (await client.CreateDatabaseIfNotExistsAsync(Database)).Database;
        var name = "orders-" + Guid.NewGuid().ToString("N");
        var container = (await database.CreateContainerAsync(name, "/partitionKey")).Container;
        var domain = new FulfillmentDomain();
        var stores = new CosmosStores(domain, container, EntityRuntime.For(domain.Orders));
        var context = OperationContext.Create();
        await using var pg = NpgsqlDataSource.Create(source);
        await using var command = pg.CreateCommand("""
            SELECT order_id, status, shipping_hold, remaining, released, private_note, cancelled_units, observation_version
              FROM cohesive_orders WHERE partition_key = 'local';
            SELECT sku, available, max_per_order, observation_version FROM cohesive_inventory WHERE partition_key = 'local';
            SELECT reservation_id, order_id, sku, quantity, observation_version FROM cohesive_reservations WHERE partition_key = 'local';
            """);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
            await stores.Orders.Upsert(context, new Order(rows.GetString(0), Scope,
                Enum.Parse<OrderStatus>(rows.GetString(1)), rows.GetBoolean(2), rows.GetInt32(3), rows.GetInt32(4),
                rows.IsDBNull(5) ? "" : rows.GetString(5), rows.GetInt32(6)), selectVersion: _ => rows.GetInt64(7));
        await rows.NextResultAsync();
        while (await rows.ReadAsync())
            await stores.Inventory.Upsert(context, new InventoryItem(rows.GetString(0), Scope, rows.GetInt32(1),
                rows.GetInt32(2)), selectVersion: _ => rows.GetInt64(3));
        await rows.NextResultAsync();
        while (await rows.ReadAsync())
            await stores.Reservations.Upsert(context, new Reservation(rows.GetString(0), Scope,
                rows.GetString(1), rows.GetString(2), rows.GetInt32(3)), selectVersion: _ => rows.GetInt64(4));
        await container.CreateItemAsync(new { id = "fault-sentinel", partitionKey = Scope }, new(Scope));
        File.WriteAllText(Pointer, name);
    }
}
