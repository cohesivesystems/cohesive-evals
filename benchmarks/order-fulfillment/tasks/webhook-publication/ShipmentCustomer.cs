using System.Net;

namespace Fulfillment.Application;

public sealed record ShipmentNotice(string OrderId, int Quantity, int Remaining);

public sealed class ShipmentCustomer(IConfiguration configuration) : IDisposable
{
    readonly HttpClient client = new() { Timeout = TimeSpan.FromSeconds(2) };
    readonly string address = configuration["SHIPMENT_WEBHOOK"] ?? throw new InvalidOperationException("Missing shipment customer");

    public async Task<bool> Deliver(string eventId, ShipmentNotice shipment, CancellationToken ct)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, address);
        request.Headers.Add("Idempotency-Key", eventId);
        var bytes = System.Text.Json.JsonSerializer.SerializeToUtf8Bytes(new
        {
            eventId, orderId = shipment.OrderId, quantity = shipment.Quantity, remaining = shipment.Remaining
        });
        request.Content = new ByteArrayContent(bytes);
        request.Content.Headers.ContentType = new("application/json");
        try
        {
            using var reply = await client.SendAsync(request, ct);
            return reply.StatusCode == HttpStatusCode.NoContent;
        }
        catch (HttpRequestException) { return false; }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested) { return false; }
    }

    public void Dispose() => client.Dispose();
}
