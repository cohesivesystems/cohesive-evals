using System.Text.Json;

namespace Fulfillment.Application;

// Provisioned at startup. A preference can only narrow the host's grant.
public sealed record Subscriber(string Id, Uri Url, string[] Granted, string[] Requested)
{
    public bool Accepts(string topic) => Granted.Contains(topic) && Requested.Contains(topic);

    public static Subscriber[] Load(IConfiguration configuration)
    {
        var subscribers = configuration["WEBHOOK_SUBSCRIPTIONS"] is { } json
            ? JsonSerializer.Deserialize<Subscriber[]>(json, JsonSerializerOptions.Web)
                ?? throw new InvalidOperationException("Missing subscriber list.")
            : [new Subscriber("customer", new Uri(configuration["SHIPMENT_WEBHOOK"]
                ?? throw new InvalidOperationException("Missing shipment customer.")), ["shipment"], ["shipment"])];
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var subscriber in subscribers)
            if (string.IsNullOrWhiteSpace(subscriber.Id) || !ids.Add(subscriber.Id) ||
                subscriber.Url.Scheme is not ("http" or "https") ||
                subscriber.Granted is null || subscriber.Requested is null)
                throw new InvalidOperationException("Invalid webhook subscription.");
        return subscribers;
    }
}
