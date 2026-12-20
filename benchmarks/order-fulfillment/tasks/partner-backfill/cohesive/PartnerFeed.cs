using Cohesive.Host.Services;
using Cohesive.Integrations;
using Cohesive.Integrations.Authoring;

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

        HttpCursorIngestion<OrderPage, PartnerOrders.Incoming> Bind(IServiceProvider sp, string flow, string path)
        {
            var orders = sp.GetRequiredService<PartnerOrders>();
            return new(new(flow, partner, "fulfillment", "local"),
                sp.GetRequiredService<IHttpClientFactory>().CreateClient("orders"), path, "orders/v1",
                records: page => page.Orders,
                nextCursor: page => page.NextCursor,
                publish: orders.Import.AsPublication(
                    accept: [Acceptance.Accepted, Acceptance.Replay],
                    reject: [Acceptance.Conflict]),
                ledger: new InMemoryIngestionLedger());
        }

        services.AddCursorIngestion(TimeSpan.FromMilliseconds(feed.GetValue<int>("IntervalMs")),
            sp => Bind(sp, "orders", "/orders"));
        if (feed["ArchivePath"] is { } archive)
            services.AddHostedService(sp => new Archive(Bind(sp, "orders-archive", archive)));
    }

    sealed class Archive(HttpCursorIngestion<OrderPage, PartnerOrders.Incoming> pages) : BackgroundService
    {
        protected override async Task ExecuteAsync(CancellationToken ct)
        {
            // Only the bounded source guarantees that an empty page is final.
            while (await pages.PollAsync(ct) > 0)
                ct.ThrowIfCancellationRequested();
        }
    }
}
