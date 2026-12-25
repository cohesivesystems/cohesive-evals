namespace Fulfillment.Application;

internal sealed record ReservationRoute(string Provider)
{
    public static ReservationRoute Register(WebApplicationBuilder builder)
    {
        var site = builder.Configuration["PartnerSite"];
        var provider = builder.Configuration[$"PartnerRoutes:{site}"];
        if (provider is not ("North" or "South"))
            throw new InvalidOperationException($"Missing or invalid reservation provider for {site}.");

        RegisterClient("North", 8181);
        RegisterClient("South", 8182);
        return new(provider);

        void RegisterClient(string name, int port) =>
            builder.Services.AddHttpClient(name, client =>
            {
                client.BaseAddress = new Uri($"http://127.0.0.1:{port}/");
                client.Timeout = TimeSpan.FromSeconds(1);
            }).ConfigurePrimaryHttpMessageHandler(() => new HttpClientHandler { AllowAutoRedirect = false });
    }
}
