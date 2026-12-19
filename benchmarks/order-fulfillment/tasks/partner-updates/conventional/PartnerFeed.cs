using System.Net.Http.Json;

namespace Fulfillment.Application;

// Both hosts use the same transport and timer. Keep the next cursor private until
// all records have committed. An empty page leaves the live position unchanged.
internal sealed record OrderPage(PartnerOrders.Incoming[] Orders, string NextCursor);

internal sealed class PartnerFeed(PartnerOrders orders, IConfiguration config, IHttpClientFactory clients,
    ILogger<PartnerFeed> logger) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        var feed = config.GetSection("PartnerFeed");
        if (feed["Url"] is not { } url) return;
        var partner = feed["Partner"] ?? throw new InvalidOperationException("Missing feed partner");
        using var http = clients.CreateClient();
        http.BaseAddress = new Uri(url);
        var source = new PartnerSource(partner, http);
        using var timer = new PeriodicTimer(TimeSpan.FromMilliseconds(feed.GetValue<int>("IntervalMs")));
        string? cursor = null;
        do
        {
            try
            {
                var page = await source.ReadAsync(cursor, ct);
                foreach (var order in page.Orders)
                    await orders.ApplyAsync(partner, order, ct);
                cursor = page.NextCursor;
            }
            catch (HttpRequestException error)
            {
                logger.LogWarning(error, "Partner unavailable, retrying current page");
            }
        } while (await timer.WaitForNextTickAsync(ct));
    }

    internal static async Task<OrderPage> GetAsync(HttpClient http, string? after, CancellationToken ct)
    {
        var path = after is null ? "/orders" : "/orders?cursor=" + Uri.EscapeDataString(after);
        return await http.GetFromJsonAsync<OrderPage>(path, ct)
            ?? throw new InvalidDataException("Missing partner page");
    }
}
