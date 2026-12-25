using Cohesive.Adapters.Postgres.Integrations;
using Cohesive.Host.Services;
using Cohesive.Integrations;
using Npgsql;

namespace Fulfillment.Application;

internal static class PartnerFeed
{
    internal sealed record OrderPage(PartnerOrders.Incoming[] Orders, string? NextCursor);

    internal static void Register(IServiceCollection services, IConfiguration config)
    {
        CursorFeedRegistration Feed<T>(IConfigurationSection site, string format,
            Func<T, PartnerOrders.Incoming[]> records, Func<T, string?> next) where T : class
        {
            var partner = site["Partner"] ?? throw new InvalidOperationException("Missing feed partner");
            services.AddHttpClient(site.Key, http => http.BaseAddress = new Uri(site["Url"]!));
            return services.AddCursorFeed<T, PartnerOrders.Incoming>(
                new("orders", partner, "fulfillment", "local"),
                client: sp => sp.GetRequiredService<IHttpClientFactory>().CreateClient(site.Key),
                format: format, records: records, nextCursor: next,
                publish: sp => sp.GetRequiredService<PartnerOrders>().Import.AsPublication(
                    accept: [Acceptance.Accepted, Acceptance.Replay],
                    reject: [Acceptance.Conflict]),
                ledger: sp => new PostgresIngestionLedger(sp.GetRequiredService<NpgsqlDataSource>()));
        }

        var feed = config.GetSection("PartnerFeed");
        if (feed["Url"] is not null)
        {
            var orders = Feed<OrderPage>(feed, "orders/v1", page => page.Orders, page => page.NextCursor);
            orders.Live("/orders", every: TimeSpan.FromMilliseconds(feed.GetValue<int>("IntervalMs")));
            if (feed["ArchivePath"] is { } archive)
                orders.Backfill(archive, until: CursorEnd.EmptyPage, flow: "orders-archive");
        }

        var cartons = config.GetSection("CartonFeed");
        if (cartons["Url"] is not null)
            Feed<CartonPage>(cartons, "cartons/v1", page => page.Normalize(), page => page.Continuation)
                .Live(new CursorPost("/changes", "after"),
                    every: TimeSpan.FromMilliseconds(cartons.GetValue<int>("IntervalMs")));
    }
}
