using Cohesive.Relations.Authoring;


namespace Fulfillment.Application;

public static class PickList
{
    public sealed record Entry(string OrderId, int Priority);
    sealed record Ticket(string Id, string Location, int Priority, string Status, bool Held, decimal Remaining, decimal Released);
    sealed record Line(string Id, string OrderId, string Sku, decimal Quantity);
    sealed record Stock(string Id, string Location, string Sku, decimal Units);
    sealed record Demand(string OrderId, int Priority, string Location, decimal Remaining, string Sku, decimal Units);
    sealed record Coverage(string OrderId, int Priority, bool Covered);
    sealed record Quantity(string OrderId, decimal Required);

    public static RelationQuery<string, Entry[]> Eligible { get; } = BuildEligible();

    static RelationQuery<string, Entry[]> BuildEligible()
    {
        var query = RelationQuery.Expression();
        var location = query.Parameter<string>("location");
        var tickets = query.Source<Ticket>().Where(t => t.Location == location.Value && t.Status == "Packed"
            && t.Remaining > 0m && (!t.Held || t.Released >= t.Remaining));
        var lines = query.Source<Line>();
        var totals = lines.Aggregate<Quantity>(g => g.Group(t => t.OrderId, l => l.OrderId).Sum(t => t.Required,l => l.Quantity));
        var complete = tickets.Join(totals,(t,q) => t.Id == q.OrderId && t.Remaining == q.Required).Left;
        var demand = complete.Join(lines, (t, l) => t.Id == l.OrderId)
            .Select((t,l) => new Demand(t.Id, t.Priority, t.Location, t.Remaining, l.Sku, l.Quantity))
            .Aggregate<Demand>(g => g.Group(d => d.OrderId, l => l.OrderId)
                .Group(d => d.Priority, l => l.Priority).Group(d => d.Location, l => l.Location)
                .Group(d => d.Remaining, l => l.Remaining).Group(d => d.Sku, l => l.Sku)
                .Sum(d => d.Units, l => l.Units));
        return demand.LeftJoin(query.Source<Stock>(), (d,s) =>
                d.Location == s.Location && d.Sku == s.Sku && d.Units <= s.Units)
            .Select((d,s) => new Coverage(d.OrderId, d.Priority, d.Sku == s.Sku))
            .GroupBy(d => new { d.OrderId,d.Priority })
            .Where(g => g.All(d => d.Covered))
            .Select(g => new Entry(g.Key.OrderId,g.Key.Priority))
            .BuildArrayQuery(new("picking/eligible"), new("EligibleTickets"), location);
    }

}
