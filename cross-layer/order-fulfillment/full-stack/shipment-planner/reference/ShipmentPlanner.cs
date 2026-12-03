using System.ClientModel;
using System.Text.Json;
using System.Text.Json.Serialization;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;

namespace Fulfillment.Application;

public sealed record PlanRequest(string OrderId, int Quantity);
public sealed record ShipmentPlan(string OrderId, int Requested, int ShipNow, int SupervisorReview);

public sealed class ShipmentPlanner(IConfiguration config, Func<IShipmentModel> createModel)
{
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        RespectRequiredConstructorParameters = true
    };
    readonly Lazy<IShipmentModel> inference = new(createModel);

    public async Task<IResult> Plan(PlanRequest request, CancellationToken token)
    {
        if (string.IsNullOrWhiteSpace(request.OrderId) || request.Quantity <= 0) return Results.BadRequest();
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
        timeout.CancelAfter(TimeSpan.FromSeconds(config.GetValue("Planner:TimeoutSeconds", 12)));
        try
        {
            var model = inference.Value;
            var transport = new StdioClientTransport(new()
            {
                Name = "fulfillment-actions", Command = config["Planner:ToolCommand"] ?? "dotnet",
                Arguments = [typeof(ShipmentPlanner).Assembly.Location, "--mcp-fulfillment"]
            });
            await using var tools = await McpClient.CreateAsync(transport, cancellationToken: timeout.Token);
            for (int attempt = 0; attempt < 2; attempt++)
            {
                var call = await model.Select(request, timeout.Token);
                if (call.Name != "order_actions") return Unavailable();
                using var args = JsonDocument.Parse(call.Arguments);
                var input = args.RootElement;
                if (input.ValueKind != JsonValueKind.Object || input.EnumerateObject().Count() != 1 ||
                    !input.TryGetProperty("orderId", out var key) || key.ValueKind != JsonValueKind.String ||
                    key.GetString() != request.OrderId) return Unavailable();
                var offer = await Read(tools, request.OrderId, timeout.Token);
                if (offer is null) return Results.NotFound();
                var candidate = await model.Propose(new(request, call, offer), timeout.Token);
                if (candidate != Feasible(request, offer)) return Unavailable();
                var current = await Read(tools, request.OrderId, timeout.Token);
                if (current is null) return Results.NotFound();
                if (candidate == Feasible(request, current)) return Results.Ok(candidate);
            }
        }
        catch (Exception error) when (!token.IsCancellationRequested && error is
            ClientResultException or HttpRequestException or JsonException or OperationCanceledException or ModelContextProtocol.McpException)
        {
            return Unavailable();
        }
        return Unavailable();
    }

    static IResult Unavailable() => Results.StatusCode(StatusCodes.Status503ServiceUnavailable);

    static ShipmentPlan Feasible(PlanRequest request, OrderActions current)
    {
        var available = current.Actions.SingleOrDefault(item => item.Name == "ship")?.MaxQuantity ?? 0;
        var now = Math.Min(request.Quantity, available);
        return new(request.OrderId, request.Quantity, now, request.Quantity - now);
    }

    static async Task<OrderActions?> Read(McpClient client, string id, CancellationToken token)
    {
        var result = await client.CallToolAsync("order_actions",
            new Dictionary<string, object?> { ["orderId"] = id }, cancellationToken: token);
        if (result.IsError == true)
        {
            if (result.Content.OfType<TextContentBlock>().Any(b => b.Text?.Contains("Order not found.", StringComparison.Ordinal) == true))
                return null;
            throw new ModelContextProtocol.McpException("Dispatch tool failed.");
        }
        if (result.Content.Count != 1 || result.Content[0] is not TextContentBlock text)
            throw new JsonException("Missing dispatch actions.");
        var actions = JsonSerializer.Deserialize<OrderActions>(text.Text!, Json);
        return actions?.OrderId == id ? actions : throw new JsonException("Unexpected dispatch order.");
    }
}
