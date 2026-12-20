using System.Net.Http.Json;
using Npgsql;

namespace Fulfillment.Application;

internal static class PartnerFeed
{
    internal static void Register(IServiceCollection services, IConfiguration config)
    {
        void RegisterSite(IConfigurationSection site, ReadPage read)
        {
            if (site["Url"] is not { } url) return;
            var partner = site["Partner"] ?? throw new InvalidOperationException("Missing feed partner");
            services.AddHttpClient(site.Key, http => http.BaseAddress = new Uri(url));

            PartnerSource Bind(IServiceProvider sp, ReadPage fetch, bool archive = false) =>
                new(sp.GetRequiredService<IHttpClientFactory>().CreateClient(site.Key), fetch, partner,
                    sp.GetRequiredService<PartnerOrders>(), sp.GetRequiredService<NpgsqlDataSource>(), archive);

            // AddHostedService deduplicates registrations of the same worker type.
            services.AddSingleton<IHostedService>(sp => new Live(Bind(sp, read),
                TimeSpan.FromMilliseconds(site.GetValue<int>("IntervalMs")), sp.GetRequiredService<ILogger<Live>>()));
            if (site.Key == "PartnerFeed" && site["ArchivePath"] is { } archive)
                services.AddHostedService(sp => new Archive(Bind(sp, Get(archive), archive: true)));
        }

        RegisterSite(config.GetSection("PartnerFeed"), Get("/orders"));
        RegisterSite(config.GetSection("CartonFeed"), ReadCartons);
    }

    static ReadPage Get(string path) => async (client, cursor, ct) =>
    {
        var url = cursor is null ? path : path + "?cursor=" + Uri.EscapeDataString(cursor);
        return await client.GetFromJsonAsync<OrderPage>(url, ct)
            ?? throw new InvalidDataException("Missing partner page");
    };

    static async Task<OrderPage> ReadCartons(HttpClient client, string? cursor, CancellationToken ct)
    {
        using var reply = await client.PostAsJsonAsync("/changes", new { after = cursor }, ct);
        reply.EnsureSuccessStatusCode();
        var page = await reply.Content.ReadFromJsonAsync<CartonPage>(ct)
            ?? throw new InvalidDataException("Missing carton page");
        return new(page.Normalize(), page.Continuation);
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
