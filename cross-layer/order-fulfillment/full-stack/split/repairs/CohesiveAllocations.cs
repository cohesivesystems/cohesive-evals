using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Npgsql;

namespace Fulfillment.Application;

public static partial class PickList
{
    sealed record Allocation(string Warehouse, decimal Units);

    public static void MapAllocations(WebApplication app)
    {
        var q = RelationQuery.Expression();
        var order = q.Parameter<string>("order");
        var allocations = q.Source<Line>().Where(l => l.OrderId == order.Value)
            .Aggregate<Allocation>(g => g.Group(a => a.Warehouse, l => l.Location)
                .Sum(a => a.Units, l => l.Quantity))
            .BuildArrayQuery(new("picking/allocations"),new("AllocatedWork"),order);
        var db = app.Services.GetRequiredService<NpgsqlDataSource>();
        var reader = Warehouse.Bind(db,authority:"orders").Query(allocations,Array.MaxLength,long.MaxValue);
        app.MapGet("/orders/{id}/pick-allocations", async (string id, IFulfillmentBackend fulfillment, CancellationToken ct) =>
        {
            if (await fulfillment.GetOrder(id) is null) return Results.NotFound();
            var rows = await reader.ReadAsync(id,ct);
            return Results.Ok(rows.OrderBy(r => r.Warehouse,StringComparer.Ordinal));
        });
    }
}
