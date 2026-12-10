namespace Fulfillment.Application;

public static class Pages
{
    public static PickRow[] Compute(string location, Snapshot data)
    {
        var lines = data.Lines.ToLookup(line => line.OrderId);
        var stock = data.Stocks.Where(row => row.Location == location).ToDictionary(row => row.Sku, row => row.Units);
        return data.Tickets
            .Where(t => t.Location == location && t.Status == "Packed" && t.Remaining > 0 && (!t.Held || t.Released >= t.Remaining))
            .Where(t => lines[t.Id].Sum(line => line.Quantity) == t.Remaining)
            .Where(t => lines[t.Id].GroupBy(line => line.Sku)
                .All(group => group.Sum(line => line.Quantity) <= stock.GetValueOrDefault(group.Key)))
            .OrderByDescending(t => t.Priority).ThenBy(t => t.Id, StringComparer.Ordinal).Take(50)
            .Select(t => new PickRow(t.Id, t.Priority)).ToArray();
    }
}
