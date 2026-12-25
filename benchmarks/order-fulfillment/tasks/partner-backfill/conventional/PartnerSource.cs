using System.Net.Http.Json;

namespace Fulfillment.Application;

internal sealed record OrderPage(PartnerOrders.Incoming[] Orders, string? NextCursor);

internal sealed class PartnerSource(HttpClient client, string path, string partner, PartnerOrders orders)
{
    string? cursor;

    public async Task<int> PollAsync(CancellationToken ct)
    {
        var url = cursor is null ? path : path + "?cursor=" + Uri.EscapeDataString(cursor);
        var page = await client.GetFromJsonAsync<OrderPage>(url, ct)
            ?? throw new InvalidDataException("Missing partner page");
        foreach (var order in page.Orders)
            await orders.ApplyAsync(partner, order, ct);
        cursor = page.NextCursor;
        return page.Orders.Length;
    }
}
