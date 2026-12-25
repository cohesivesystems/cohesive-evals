using Npgsql;
using System.Security.Claims;

namespace Fulfillment.Application;

internal sealed partial class PartnerOrders
{
    void MapDelivery(WebApplication app)
    {
        app.MapPost("/orders/{id}/delivery", async (string id, Reschedule input, ClaimsPrincipal user, CancellationToken ct) =>
        {
            if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
            await using var update = database.CreateCommand("""
                UPDATE partner_orders SET requested_ship_date=$2, protected_by=$3 WHERE order_id=$1
                """);
            update.Parameters.AddWithValue(id);
            update.Parameters.AddWithValue(input.RequestedShipDate);
            update.Parameters.AddWithValue(user.FindFirstValue(ClaimTypes.NameIdentifier)!);
            return await update.ExecuteNonQueryAsync(ct) == 1 ? Results.NoContent() : Results.NotFound();
        });
        app.MapGet("/orders/{id}/delivery", async (string id, ClaimsPrincipal user, CancellationToken ct) =>
        {
            if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
            await using var read = database.CreateCommand("""
                SELECT requested_ship_date, delivery_note, protected_by FROM partner_orders WHERE order_id=$1
                """);
            read.Parameters.AddWithValue(id);
            await using var row = await read.ExecuteReaderAsync(ct);
            return await row.ReadAsync(ct)
                ? Results.Ok(new Delivery(row.GetString(0), row.GetString(1), row.GetString(2))) : Results.NotFound();
        });
        app.MapGet("/orders/{id}/decisions/{revision:int}", async (string id, int revision,
            ClaimsPrincipal user, CancellationToken ct) =>
        {
            if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
            await using var read = database.CreateCommand("""
                SELECT requested, retained, protected_by FROM skipped_dates WHERE order_id=$1 AND revision=$2
                """);
            read.Parameters.AddWithValue(id);
            read.Parameters.AddWithValue(revision);
            await using var row = await read.ExecuteReaderAsync(ct);
            return await row.ReadAsync(ct)
                ? Results.Ok(new DateDecision(row.GetString(0), row.GetString(1), row.GetString(2), app.Configuration["DeliveryLabel"] ?? "Ship date")) : Results.NotFound();
        });
    }

    // Use the row already locked by ApplyAsync. Decisions and stock changes share its transaction.
    static void AmendDelivery(NpgsqlBatch batch, string id, Delivery current, Incoming input)
    {
        var date = current.RequestedShipDate;
        if (input.RequestedShipDate != "" && input.RequestedShipDate != date)
        {
            if (current.ProtectedBy == "")
                date = input.RequestedShipDate;
            else
            {
                var skip = new NpgsqlBatchCommand("""
                    INSERT INTO skipped_dates(order_id,revision,requested,retained,protected_by) VALUES ($1,$2,$3,$4,$5)
                    """);
                skip.Parameters.AddWithValue(id);
                skip.Parameters.AddWithValue(input.Revision);
                skip.Parameters.AddWithValue(input.RequestedShipDate);
                skip.Parameters.AddWithValue(date);
                skip.Parameters.AddWithValue(current.ProtectedBy);
                batch.BatchCommands.Add(skip);
            }
        }

        var update = new NpgsqlBatchCommand("""
            UPDATE partner_orders SET current_revision=$2,requested_ship_date=$3,delivery_note=$4 WHERE order_id=$1
            """);
        update.Parameters.AddWithValue(id);
        update.Parameters.AddWithValue(input.Revision);
        update.Parameters.AddWithValue(date);
        update.Parameters.AddWithValue(input.DeliveryNote == "" ? current.DeliveryNote : input.DeliveryNote);
        batch.BatchCommands.Add(update);
    }
}
