using System.ComponentModel;
using System.Text.Json;
using System.Text.Json.Serialization;
using ModelContextProtocol;
using ModelContextProtocol.Server;

namespace Fulfillment.Application;

public sealed record ActionOffer(string Name,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] int? MinQuantity = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] int? MaxQuantity = null);
public sealed record OrderActions(string OrderId, IReadOnlyList<ActionOffer> Actions);

public sealed class DispatchActions(Func<string, Task<Order?>> load, DispatchRules rules)
{
    public async Task<OrderActions?> Find(string id)
    {
        if (await load(id) is not { } order) return null;
        var actions = new List<ActionOffer>();
        foreach (var (name, accepts) in rules.Commands)
        {
            if (name is "ship" or "release-quantity")
            {
                // Both quantity commands accept a contiguous positive prefix bounded by Remaining.
                var lower = 0;
                var upper = order.Remaining;
                while (lower < upper)
                {
                    int mid = lower + (int)(((long)upper - lower + 1) / 2);
                    if (accepts(order, mid)) lower = mid;
                    else upper = mid - 1;
                }
                if (lower > 0) actions.Add(new(name, 1, lower));
            }
            else if (accepts(order, 1)) actions.Add(new(name));
        }
        return new(id, actions.OrderBy(a => a.Name, StringComparer.Ordinal).ToArray());
    }

    public async Task RunMcp()
    {
        var builder = Host.CreateApplicationBuilder();
        builder.Logging.ClearProviders(); // stdout is reserved for the stdio protocol.
        builder.Services.AddSingleton(this);
        builder.Services.AddMcpServer().WithStdioServerTransport().WithTools<ProductTools>();
        using var host = builder.Build();
        await host.RunAsync();
    }
}

[McpServerToolType]
internal sealed class ProductTools(DispatchActions discovery)
{
    [McpServerTool(Name = "order_actions", ReadOnly = true), Description("Inspect an order's feasible dispatch actions and quantity bounds.")]
    public async Task<string> Get(string orderId)
    {
        var result = await discovery.Find(orderId) ?? throw new McpException("Order not found.");
        return JsonSerializer.Serialize(result, JsonSerializerOptions.Web);
    }
}
