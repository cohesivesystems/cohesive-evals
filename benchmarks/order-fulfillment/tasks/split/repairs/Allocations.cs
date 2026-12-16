using Npgsql;
namespace Fulfillment.Application;

internal sealed record Allocation(string Warehouse, long Units);
internal static class Allocations
{
    public static void Map(WebApplication app) =>
        app.MapGet("/orders/{id}/pick-allocations", async (string id, IFulfillmentBackend fulfillment, NpgsqlDataSource db, CancellationToken ct) =>
        {
            if (await fulfillment.GetOrder(id) is null) return Results.NotFound();
            await using var command = db.CreateCommand("""
                SELECT COALESCE(l.warehouse,a.location), SUM(l.quantity)::bigint
                FROM picking_line l JOIN picking_assignment a ON a.order_id=l.order_id
                WHERE l.order_id=$1 GROUP BY COALESCE(l.warehouse,a.location)
                """);
            command.Parameters.AddWithValue(id);
            await using var reader = await command.ExecuteReaderAsync(ct);
            var result = new List<Allocation>();
            while (await reader.ReadAsync(ct)) result.Add(new(reader.GetString(0),reader.GetInt64(1)));
            return Results.Ok(result.OrderBy(x=>x.Warehouse,StringComparer.Ordinal));
        });
}
