using Cohesive.Host.Services;
using Cohesive.Integrations;
using Cohesive.Integrations.Authoring;

namespace Fulfillment.Application;

internal static class PartnerFeed
{
    internal sealed record OrderPage(PartnerOrders.Incoming[] Orders, string NextCursor);

    internal static void Register(IServiceCollection services, IConfiguration config)
    {
        var feed = config.GetSection("PartnerFeed");
        if (feed["Url"] is not { } url) return;
        var partner = feed["Partner"] ?? throw new InvalidOperationException("Missing feed partner");
        services.AddHttpClient();
        services.AddCursorIngestion(TimeSpan.FromMilliseconds(feed.GetValue<int>("IntervalMs")), sp =>
        {
            var http = sp.GetRequiredService<HttpClient>();
            http.BaseAddress = new Uri(url);
            var orders = sp.GetRequiredService<PartnerOrders>();
            return new HttpCursorIngestion<OrderPage, PartnerOrders.Incoming>(
                new("orders", partner, "fulfillment", "local"), http, "/orders", "orders/v1",
                records: page => page.Orders,
                nextCursor: page => page.NextCursor,
                publish: orders.Import.AsPublication(
                    accept: [Acceptance.Accepted, Acceptance.Replay],
                    reject: [Acceptance.Conflict]),
                ledger: new InMemoryIngestionLedger());
        });
    }
}
