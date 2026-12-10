using System.Text.Json;
using Microsoft.Azure.Cosmos;

namespace Fulfillment.Application;

public sealed record Ticket(string Id, string Location, int Priority, string Status, bool Held,
    decimal Remaining, decimal Released);
public sealed record Line(string Id, string OrderId, string Sku, decimal Quantity);
public sealed record Stock(string Id, string Location, string Sku, decimal Units);
public sealed record Snapshot(Ticket[] Tickets, Line[] Lines, Stock[] Stocks);

public sealed class Documents(CosmosClient client)
{
    readonly Container source = client.GetContainer("warehouse", "dispatch");
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    async Task<List<WarehouseDocument>> Read(string partition, string predicate, CancellationToken ct)
    {
        using var feed = source.GetItemQueryIterator<WarehouseDocument>(
            "SELECT c.kind, c.body FROM c WHERE " + predicate,
            requestOptions: new QueryRequestOptions { PartitionKey = new PartitionKey(partition), MaxItemCount = 500 });
        var rows = new List<WarehouseDocument>();
        while (feed.HasMoreResults)
        {
            var page = await feed.ReadNextAsync(ct);
            if (rows.Count + page.Count > 4096) throw new InvalidDataException("Warehouse snapshot exceeds its bound.");
            rows.AddRange(page);
        }
        return rows;
    }

    public async Task<Snapshot> Load(string location, CancellationToken ct)
    {
        var rows = await Read(location == "H" ? "independent" : "dispatch",
            "c.kind IN ('order','assignment','line','stock')", ct);
        IEnumerable<JsonElement> Bodies(string kind) => rows.Where(r => r.Kind == kind).Select(r => r.Body);
        var assignments = Bodies("assignment").ToDictionary(a => a.GetProperty("order_id").GetString()!, StringComparer.Ordinal);
        var tickets = new List<Ticket>();
        foreach (var order in Bodies("order"))
        {
            var id = order.GetProperty("id").GetString()!;
            if (!assignments.TryGetValue(id, out var assignment)) continue;
            tickets.Add(new(id, assignment.GetProperty("location").GetString()!, assignment.GetProperty("priority").GetInt32(),
                order.GetProperty("status").GetString()!, order.GetProperty("shipping_hold").GetBoolean(),
                order.GetProperty("remaining").GetDecimal(), order.GetProperty("released").GetDecimal()));
        }
        var lines = Bodies("line").Select(row => new Line(row.GetProperty("id").GetString()!,
            row.GetProperty("order_id").GetString()!, row.GetProperty("sku").GetString()!, row.GetProperty("quantity").GetDecimal()));
        var stocks = Bodies("stock").Select(row => new Stock(
            JsonSerializer.Serialize(new[] { row.GetProperty("location"), row.GetProperty("sku") }),
            row.GetProperty("location").GetString()!, row.GetProperty("sku").GetString()!, row.GetProperty("units").GetDecimal()));
        return new(tickets.ToArray(), lines.ToArray(), stocks.ToArray());
    }

    public async Task<ReviewItem[]> Reviews(CancellationToken ct) =>
        (await Read("dispatch", "c.kind = 'review'", ct))
            .Select(row => row.Body.Deserialize<ReviewItem>(Json)!).OrderBy(row => long.Parse(row.Id)).ToArray();

    public async Task Record(Delivery item, CancellationToken ct)
    {
        var before = item.PreviousLine.OrderId;
        var after = item.CurrentLine.OrderId;
        if (before == after) return;
        var review = new ReviewItem(item.EventId.ToString(), item.CurrentLine.Id, before, after);
        var doc = new { id = "review:" + review.Id, partitionKey = "dispatch", kind = "review", body = review };
        try
        {
            await source.CreateItemAsync(doc, new PartitionKey(doc.partitionKey), cancellationToken: ct);
        }
        catch (CosmosException ex) when (ex.StatusCode == System.Net.HttpStatusCode.Conflict)
        {
            var prior = await source.ReadItemAsync<WarehouseDocument>(doc.id, new PartitionKey(doc.partitionKey), cancellationToken: ct);
            if (prior.Resource.Body.Deserialize<ReviewItem>(Json) != review) throw;
        }
    }
}
