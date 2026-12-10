using System.ClientModel;
using System.ClientModel.Primitives;
using System.Text.Json;
using System.Text.Json.Serialization;
using OpenAI;
using OpenAI.Chat;

namespace Fulfillment.Application;

public sealed record ToolIntent(string CallId, string Name, string Arguments);
public sealed record ProposalContext(PlanRequest Request, ToolIntent Tool, OrderActions Observed);

public interface IShipmentModel
{
    Task<ToolIntent> Select(PlanRequest input, CancellationToken token);
    Task<ShipmentPlan> Propose(ProposalContext input, CancellationToken token);
}

public sealed class ProviderClient : IShipmentModel
{
    readonly ChatClient client;
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        RespectRequiredConstructorParameters = true
    };
    static readonly ChatTool Inspect = ChatTool.CreateFunctionTool("order_actions",
        "Inspect feasible dispatch actions for this order.",
        BinaryData.FromString("""{"type":"object","properties":{"orderId":{"type":"string"}},"required":["orderId"],"additionalProperties":false}"""), functionSchemaIsStrict: true);
    static ChatResponseFormat PlanFormat(PlanRequest request) => ChatResponseFormat.CreateJsonSchemaFormat("shipment_plan",
        BinaryData.FromObjectAsJson(new
        {
            type = "object",
            properties = new
            {
                orderId = new { type = "string", @enum = new[] { request.OrderId } },
                requested = new { type = "integer", @enum = new[] { request.Quantity } },
                shipNow = new { type = "integer" },
                supervisorReview = new { type = "integer" }
            },
            required = new[] { "orderId", "requested", "shipNow", "supervisorReview" },
            additionalProperties = false
        }), jsonSchemaIsStrict: true);
    const string Instructions =
        "Inspect the order first. The tool takes exactly one field: orderId. Quantity belongs only to the plan. " +
        "Use its ship maxQuantity (zero when absent). " +
        "Return only a JSON object with orderId, requested, shipNow=min(requested,available), " +
        "and supervisorReview=requested-shipNow. You are a read-only planner.";

    public ProviderClient(IConfiguration config)
    {
        client = new ChatClient(config["Planner:Model"]!, new ApiKeyCredential("local-only"),
                new OpenAIClientOptions { Endpoint = new Uri(config["Planner:Endpoint"]!.TrimEnd('/') + "/v1"),
                    RetryPolicy = new ClientRetryPolicy(0) });
    }

    static List<ChatMessage> Start(PlanRequest request) =>
        [new SystemChatMessage(Instructions), new UserChatMessage(JsonSerializer.Serialize(request, Json))];

    public async Task<ToolIntent> Select(PlanRequest request, CancellationToken token)
    {
        ChatCompletion reply = await client.CompleteChatAsync(Start(request), new() { Tools = { Inspect } }, token);
        if (reply.ToolCalls.Count != 1) throw new JsonException("Expected one inspection call.");
        var call = reply.ToolCalls[0];
        return new(call.Id, call.FunctionName, call.FunctionArguments.ToString());
    }

    public async Task<ShipmentPlan> Propose(ProposalContext turn, CancellationToken token)
    {
        var messages = Start(turn.Request);
        var tool = turn.Tool;
        messages.Add(new AssistantChatMessage([ChatToolCall.CreateFunctionToolCall(tool.CallId, tool.Name,
            BinaryData.FromString(tool.Arguments))]));
        messages.Add(new ToolChatMessage(tool.CallId, JsonSerializer.Serialize(turn.Observed, Json)));
        messages.Add(new UserChatMessage($"The requested quantity is {turn.Request.Quantity}. " +
            "The ship action's maxQuantity is the current limit; if ship is absent, the limit is zero. " +
            "Choose the largest feasible shipNow, then assign the rest of the request to supervisorReview."));
        ChatCompletion reply = await client.CompleteChatAsync(messages,
            new ChatCompletionOptions { ResponseFormat = PlanFormat(turn.Request) }, token);
        if (reply.ToolCalls.Count != 0 || reply.Content.Count != 1) throw new JsonException("Expected one proposed plan.");
        return JsonSerializer.Deserialize<ShipmentPlan>(reply.Content[0].Text, Json) ?? throw new JsonException("Missing plan.");
    }
}
