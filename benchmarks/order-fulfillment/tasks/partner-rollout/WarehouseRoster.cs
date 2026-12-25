namespace Fulfillment.Application;

// Operations supplies a frozen scope for the approved rollout, independent of provider pages.
internal sealed record WarehouseRoster(string Warehouse, string OrderId)
{
    internal static string[] North(IConfiguration configuration) =>
        (configuration.GetSection("WarehouseRoster").Get<WarehouseRoster[]>() ?? [])
        .Where(x => x.Warehouse == "north")
        .Select(x => x.OrderId).ToArray();
}
