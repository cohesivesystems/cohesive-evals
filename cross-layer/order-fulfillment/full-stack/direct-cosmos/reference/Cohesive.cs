namespace Fulfillment.Application;

public static class Pages
{
    public static PickRow[] Compute(string location, Snapshot data) =>
        PickList.Eligible.EvaluateInMemory(location,
            sources => sources.Bind(data.Tickets).Bind(data.Lines).Bind(data.Stocks), maximumRows: 4096)
            .OrderByDescending(t => t.Priority).ThenBy(t => t.OrderId, StringComparer.Ordinal).Take(50).ToArray();
}
