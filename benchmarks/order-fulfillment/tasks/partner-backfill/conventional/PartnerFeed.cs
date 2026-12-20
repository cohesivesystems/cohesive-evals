namespace Fulfillment.Application;

internal static class PartnerFeed
{
    internal static void Register(IServiceCollection services, IConfiguration config)
    {
        var feed = config.GetSection("PartnerFeed");
        if (feed["Url"] is not { } url) return;
        var partner = feed["Partner"] ?? throw new InvalidOperationException("Missing feed partner");
        services.AddHttpClient("orders", http => http.BaseAddress = new Uri(url));

        PartnerSource Bind(IServiceProvider sp, string path) =>
            new(sp.GetRequiredService<IHttpClientFactory>().CreateClient("orders"), path, partner,
                sp.GetRequiredService<PartnerOrders>());

        services.AddHostedService(sp => new Live(Bind(sp, "/orders"),
            TimeSpan.FromMilliseconds(feed.GetValue<int>("IntervalMs")), sp.GetRequiredService<ILogger<Live>>()));
        if (feed["ArchivePath"] is { } archive)
            services.AddHostedService(sp => new Archive(Bind(sp, archive)));
    }

    sealed class Live(PartnerSource pages, TimeSpan interval, ILogger<Live> logger) : BackgroundService
    {
        protected override async Task ExecuteAsync(CancellationToken ct)
        {
            using var timer = new PeriodicTimer(interval);
            do
            {
                try
                {
                    await pages.PollAsync(ct);
                }
                catch (HttpRequestException error)
                {
                    logger.LogWarning(error, "Partner unavailable, retrying current page");
                }
            } while (await timer.WaitForNextTickAsync(ct));
        }
    }

    sealed class Archive(PartnerSource pages) : BackgroundService
    {
        protected override async Task ExecuteAsync(CancellationToken ct)
        {
            // Only the bounded source guarantees that an empty page is final.
            while (await pages.PollAsync(ct) > 0)
                ct.ThrowIfCancellationRequested();
        }
    }
}
