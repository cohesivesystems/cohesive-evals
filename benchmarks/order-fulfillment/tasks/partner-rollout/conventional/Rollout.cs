using System.Security.Claims;

namespace Fulfillment.Application;

internal sealed partial class PartnerOrders
{
    void MapRollout(WebApplication app)
    {
        var ids = WarehouseRoster.North(app.Configuration);
        app.MapPost("/warehouses/{warehouse}/delivery-policy", async (string warehouse, ClaimsPrincipal user, CancellationToken ct) =>
        {
            if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
            if (warehouse != "north" || ids.Length == 0) return Results.NotFound();
            foreach (var id in ids)
            {
                await using var change = database.CreateCommand("""
                    UPDATE partner_orders SET date_policy=$2
                    WHERE order_id=$1 AND date_policy='' AND service_class<>''
                    """);
                change.Parameters.AddWithValue(id);
                change.Parameters.AddWithValue(DeliveryPolicy.PartnerFirst);
                if (await change.ExecuteNonQueryAsync(ct) == 1) continue;

                await using var read = database.CreateCommand("SELECT date_policy FROM partner_orders WHERE order_id=$1");
                read.Parameters.AddWithValue(id);
                if (await read.ExecuteScalarAsync(ct) as string != DeliveryPolicy.PartnerFirst)
                    return Results.Conflict();
            }
            return Results.NoContent();
        });
    }
}
