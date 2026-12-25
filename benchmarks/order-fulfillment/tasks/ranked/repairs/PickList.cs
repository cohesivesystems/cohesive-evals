using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Npgsql;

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

    public static void MapPickList(this WebApplication app)
    {
        var db = app.Services.GetRequiredService<NpgsqlDataSource>();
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
        var eligible = demand.LeftJoin(query.Source<Stock>(), (d,s) =>
                d.Location == s.Location && d.Sku == s.Sku && d.Units <= s.Units)
            .Select((d,s) => new Coverage(d.OrderId, d.Priority, d.Sku == s.Sku))
            .GroupBy(d => new { d.OrderId,d.Priority })
            .Where(g => g.All(d => d.Covered))
            .Select(g => new Entry(g.Key.OrderId,g.Key.Priority))
            .BuildArrayQuery(new("picking/eligible"), new("EligibleTickets"), location);
        var reader = Warehouse.Bind(db, authority: "orders").Query(eligible, maximumRows: 120,
            maximumBytes: 120L * ((1L << 30) + sizeof(int)));
        app.MapGet("/locations/{id}/pick-list", async (string id, CancellationToken ct) =>
            (await reader.ReadAsync(id,ct)).OrderByDescending(x => x.Priority)
                .ThenBy(x => x.OrderId,StringComparer.Ordinal).Take(50).ToArray());
    }

    static readonly PostgresPersistenceBindings Warehouse = PostgresPersistenceBindings.Define(new("orders"), db =>
    {
        var text = new PostgresRelationQueryColumnOptions(scalarType: PostgresRelationQueryScalarType.Text,
            textSemantics: new("C", PostgresRelationQueryTextEqualitySemantics.Ordinal));
        var units = new PostgresRelationQueryColumnOptions(numericDomain: new(28,0,"picking_units","int32 ticket units"),
            decimalAggregates: new(PostgresRelationQueryDecimalAggregateGuarantee.SumIntermediateRange,
                "int32 rows in the fixture","picking source contract"));
        db.ReadTable<Ticket>("picking_orders", t => t.Identity(x => x.Id,text)
            .Column(x => x.Location,text).Column(x => x.Status,text).Column(x => x.Remaining,units).Column(x => x.Released,units));
        db.ReadTable<Line>("picking_lines", t => t.Identity(x => x.Id,text)
            .Column(x => x.OrderId,text).Column(x => x.Sku,text).Column(x => x.Quantity,units));
        db.ReadTable<Stock>("picking_stocks", t => t.Identity(x => x.Id,text)
            .Column(x => x.Location,text).Column(x => x.Sku,text).Column(x => x.Units,units));
    });
}
