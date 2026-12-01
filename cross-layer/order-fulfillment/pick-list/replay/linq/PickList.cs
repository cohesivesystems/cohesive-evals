using Cohesive.Relations.IR;
using Npgsql;
using Cohesive.Adapters.Sql;
using Cohesive.Adapters.Postgres;
using Cohesive.Model;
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
        var artifact = Compile();
        app.MapGet("/locations/{id}/pick-list", async (string id, CancellationToken cancellation) =>
        {
            var statement = Bind(artifact, id);
            await using var command = database.CreateCommand(statement.Text);
            foreach (var parameter in statement.Parameters)
                command.Parameters.AddWithValue(parameter.Value!);
            await using var reader = await command.ExecuteReaderAsync(cancellation);
            var rows = new List<Pick>(50);
            while (await reader.ReadAsync(cancellation))
                rows.Add(new(reader.GetString(reader.GetOrdinal(nameof(Pick.OrderId))),
                    reader.GetInt32(reader.GetOrdinal(nameof(Pick.Priority)))));
            return rows;
        });
    }

    public static async Task Explain(string connection)
    {
        await using var database = NpgsqlDataSource.Create(connection);
        var statement = Bind(Compile(), "L00");
        await using var command = database.CreateCommand("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement.Text);
        foreach (var parameter in statement.Parameters)
            command.Parameters.AddWithValue(parameter.Value!);
        Console.WriteLine(await command.ExecuteScalarAsync());
    }

    public static void Describe(string directory) =>
        File.WriteAllText(Path.Combine(directory, "compiled.sql"), Bind(Compile(), "L00").Text);

    static SqlStatement Bind(PostgresRelationQueryCompiledArtifact artifact, string location) =>
        artifact.Bind(new Dictionary<QueryParameterId, ObservationValue>
        {
            [new("location")] = ObservationValue.FromString(location)
        });

    static PostgresRelationQueryCompiledArtifact Compile()
    {
        return Warehouse.Prepare(BuildQuery());
    }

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
            .Take(50)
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

record WarehouseOrder(string Id, string Location, int Priority, string Status, bool Held);
record ReservationLine(string Id, string OrderId, string Sku, decimal Quantity);
record LocationStock(string Id, string Location, string Sku, decimal Units);
record Line(string OrderId, int Priority, string Location, string Sku, decimal Quantity);
record Demand(string OrderId, int Priority, string Location, string Sku, decimal Required);
record Checked(string OrderId, int Priority, bool Covered);
public record Pick(string OrderId, int Priority);
