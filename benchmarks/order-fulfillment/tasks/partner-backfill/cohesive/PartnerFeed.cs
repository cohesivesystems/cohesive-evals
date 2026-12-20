using Cohesive.Host.Services;
using Cohesive.Integrations;

namespace Fulfillment.Application;

internal static class PartnerFeed
{
    internal sealed record OrderPage(PartnerOrders.Incoming[] Orders, string? NextCursor);

    internal static void Register(IServiceCollection services, IConfiguration config)
    {
        var feed = config.GetSection("PartnerFeed");
        if (feed["Url"] is not { } url) return;
        var partner = feed["Partner"] ?? throw new InvalidOperationException("Missing feed partner");
        services.AddHttpClient("orders", http => http.BaseAddress = new Uri(url));

        var orders = services.AddCursorFeed<OrderPage, PartnerOrders.Incoming>(
            new("orders", partner, "fulfillment", "local"),
            client: sp => sp.GetRequiredService<IHttpClientFactory>().CreateClient("orders"),
            format: "orders/v1",
            records: page => page.Orders,
            nextCursor: page => page.NextCursor,
            publish: sp => sp.GetRequiredService<PartnerOrders>().Import.AsPublication(
                accept: [Acceptance.Accepted, Acceptance.Replay],
                reject: [Acceptance.Conflict]),
            ledger: _ => new InMemoryIngestionLedger());

        orders.Live("/orders", every: TimeSpan.FromMilliseconds(feed.GetValue<int>("IntervalMs")));
        if (feed["ArchivePath"] is { } archive)
            orders.Backfill(archive, until: CursorEnd.EmptyPage, flow: "orders-archive");
    }
}
