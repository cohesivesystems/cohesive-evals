using Npgsql;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;

namespace Fulfillment.Application;

public static class PickList
{
    public static async Task MapPickList(this WebApplication app)
    {
        var database = app.Services.GetRequiredService<NpgsqlDataSource>();
        await using var migration = database.CreateCommand(await File.ReadAllTextAsync(
            Path.Combine(AppContext.BaseDirectory, "pick-schema.sql")));
        await migration.ExecuteNonQueryAsync();
        var pickList = Prepare(database);
        app.MapGet("/locations/{id}/pick-list", (string id, CancellationToken ct) =>
            pickList.ReadAsync(id, ct));
    }

    const int PageSize = 50;
    // The contract has no ID length limit. Allow a PostgreSQL text value and an int32 per row.
    const long PageScalarBytes = PageSize * ((1L << 30) + sizeof(int));

    public static RelationQuery<string, Pick[]> ByLocation { get; } = BuildQuery();

    public static PostgresQueryReader<string, Pick[]> Prepare(NpgsqlDataSource database) =>
        Warehouse.Bind(database, authority: "orders")
            .Query(ByLocation, maximumRows: PageSize, maximumBytes: PageScalarBytes);

    static RelationQuery<string, Pick[]> BuildQuery()
    {
        var q = RelationQuery.Expression();
        var location = q.Parameter<string>("location");
        var orders = q.Source<WarehouseOrder>();
        var lines = q.Source<ReservationLine>();
        var stocks = q.Source<LocationStock>();
        var candidates = orders.Where(o => o.Location == location.Value && o.Status == "Packed" && !o.Held);
        var joined = candidates.Join(lines, (o, r) => o.Id == r.OrderId)
            .Select((o, r) => new Line(o.Id, o.Priority, o.Location, r.Sku, r.Quantity));
        var demand = joined.Aggregate<Demand>(g => g
            .Group(d => d.OrderId, r => r.OrderId)
            .Group(d => d.Priority, r => r.Priority)
            .Group(d => d.Location, r => r.Location)
            .Group(d => d.Sku, r => r.Sku)
            .Sum(d => d.Required, r => r.Quantity));
        var checkedDemand = demand.LeftJoin(stocks, (d, s) => d.Location == s.Location && d.Sku == s.Sku && d.Required <= s.Units)
            .Select((d, s) => new Checked(d.OrderId, d.Priority, s.Sku == d.Sku));
        return checkedDemand
            .GroupBy(d => new { d.OrderId, d.Priority })
            .Where(g => g.All(d => d.Covered))
            .Select(g => new Pick(g.Key.OrderId, g.Key.Priority))
            .OrderByDescending(p => p.Priority)
            .ThenBy(p => p.OrderId)
            .Take(PageSize)
            .BuildArrayQuery(new("warehouse/pick-list"), new("PickList"), location);
    }

    static readonly PostgresPersistenceBindings Warehouse = PostgresPersistenceBindings.Define(new("orders"), db =>
    {
        var text = new PostgresRelationQueryColumnOptions(scalarType: PostgresRelationQueryScalarType.Text,
            textSemantics: new("C", PostgresRelationQueryTextEqualitySemantics.Ordinal));
        var key = new PostgresRelationQueryColumnOptions(scalarType: PostgresRelationQueryScalarType.Text,
            textSemantics: new("C", PostgresRelationQueryTextEqualitySemantics.Ordinal, PostgresRelationQueryTextOrderingSemantics.Ordinal,
                new("pick_ascii_id", "frozen ASCII order identities")), ordering: PostgresRelationQueryOrderingCapability.Exact | PostgresRelationQueryOrderingCapability.StableUnique);
        var number = new PostgresRelationQueryColumnOptions(numericDomain: new(28, 0, "pick_units", "int32 source units"),
            decimalAggregates: new(PostgresRelationQueryDecimalAggregateGuarantee.SumIntermediateRange,
                "positive int32 lines in bounded snapshots", "pick-list replay"));
        db.ReadTable<WarehouseOrder>("pick_orders", t => t
            .Identity(o => o.Id, key)
            .Column(o => o.Priority, new(ordering: PostgresRelationQueryOrderingCapability.Exact))
            .Column(o => o.Location, text)
            .Column(o => o.Status, text, "warehouse_status"));
        db.ReadTable<ReservationLine>("replay_lines", t => t
            .Identity(r => r.Id, text).Column(r => r.OrderId, text)
            .Column(r => r.Sku, text).Column(r => r.Quantity, number));
        db.ReadTable<LocationStock>("replay_stock", t => t
            .Identity(s => s.Id, text).Column(s => s.Location, text)
            .Column(s => s.Sku, text).Column(s => s.Units, number));
    });
}

public record WarehouseOrder(string Id, string Location, int Priority, string Status, bool Held);
public record ReservationLine(string Id, string OrderId, string Sku, decimal Quantity);
public record LocationStock(string Id, string Location, string Sku, decimal Units);
record Line(string OrderId, int Priority, string Location, string Sku, decimal Quantity);
record Demand(string OrderId, int Priority, string Location, string Sku, decimal Required);
record Checked(string OrderId, int Priority, bool Covered);
public record Pick(string OrderId, int Priority);
