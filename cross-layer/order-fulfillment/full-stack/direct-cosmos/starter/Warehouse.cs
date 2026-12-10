using System.Text.Json;
using Microsoft.Azure.Cosmos;

namespace Fulfillment.Application;

public sealed record WarehousePage(string Location, PickRow[] Items);
public sealed record WarehouseDocument(string Kind, JsonElement Body);
public sealed record ReviewItem(string Id, string LineId, string PreviousOrderId, string OrderId);

public static class Warehouse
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
}
