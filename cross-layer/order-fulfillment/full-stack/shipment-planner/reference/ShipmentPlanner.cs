using System.ClientModel;
using System.ClientModel.Primitives;
using System.Text.Json;
using System.Text.Json.Serialization;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;
using OpenAI;
using OpenAI.Chat;

namespace Fulfillment.Application;

public sealed record PlanRequest(string OrderId, int Quantity);
public sealed record ShipmentPlan(string OrderId, int Requested, int ShipNow, int SupervisorReview);

public sealed class ShipmentPlanner(IConfiguration config)
{
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        RespectRequiredConstructorParameters = true
    };
    static readonly ChatTool Inspect = ChatTool.CreateFunctionTool("order_actions",
        "Inspect feasible dispatch actions for this order.",
        BinaryData.FromString("""{"type":"object","properties":{"orderId":{"type":"string"}},"required":["orderId"],"additionalProperties":false}"""), functionSchemaIsStrict: true);
    const string Instructions =
        "Inspect the order first. The tool takes exactly one field: orderId. Quantity belongs only to the plan. " +
        "Use its ship maxQuantity (zero when absent). " +
        "Return only a JSON object with orderId, requested, shipNow=min(requested,available), " +
        "and supervisorReview=requested-shipNow. You are a read-only planner.";

    public async Task<IResult> Plan(PlanRequest request, CancellationToken token)
    {
        if (string.IsNullOrWhiteSpace(request.OrderId) || request.Quantity <= 0) return Results.BadRequest();
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
        timeout.CancelAfter(TimeSpan.FromSeconds(config.GetValue("Planner:TimeoutSeconds", 12)));
        try
        {
            var model = new ChatClient(config["Planner:Model"]!, new ApiKeyCredential("local-only"),
                new OpenAIClientOptions { Endpoint = new Uri(config["Planner:Endpoint"]!.TrimEnd('/') + "/v1"),
                    RetryPolicy = new ClientRetryPolicy(0) });
            var transport = new StdioClientTransport(new()
            {
                Name = "fulfillment-actions", Command = config["Planner:ToolCommand"] ?? "dotnet",
                Arguments = [typeof(ShipmentPlanner).Assembly.Location, "--mcp-fulfillment"]
            });
            await using var tools = await McpClient.CreateAsync(transport, cancellationToken: timeout.Token);
            for (int attempt = 0; attempt < 2; attempt++)
            {
                List<ChatMessage> messages = [new SystemChatMessage(Instructions),
                    new UserChatMessage(JsonSerializer.Serialize(request, Json))];
                ChatCompletion prompt = await model.CompleteChatAsync(messages, new() { Tools = { Inspect } }, timeout.Token);
                if (prompt.ToolCalls.Count != 1) return Unavailable();
                var call = prompt.ToolCalls[0];
                if (call.FunctionName != "order_actions") return Unavailable();
                using var args = JsonDocument.Parse(call.FunctionArguments.ToMemory());
                var input = args.RootElement;
                if (input.ValueKind != JsonValueKind.Object || input.EnumerateObject().Count() != 1 ||
                    !input.TryGetProperty("orderId", out var key) || key.ValueKind != JsonValueKind.String ||
                    key.GetString() != request.OrderId) return Unavailable();
                var offer = await Read(tools, request.OrderId, timeout.Token);
                if (offer is null) return Results.NotFound();
                messages.Add(new AssistantChatMessage(prompt));
                messages.Add(new ToolChatMessage(call.Id, JsonSerializer.Serialize(offer, Json)));
                ChatCompletion reply = await model.CompleteChatAsync(messages, new ChatCompletionOptions(), timeout.Token);
                if (reply.ToolCalls.Count != 0 || reply.Content.Count != 1) return Unavailable();
                var candidate = JsonSerializer.Deserialize<ShipmentPlan>(reply.Content[0].Text, Json);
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
