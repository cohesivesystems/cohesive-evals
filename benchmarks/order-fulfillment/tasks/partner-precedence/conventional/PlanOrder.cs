using Npgsql;
using System.Security.Claims;

namespace Fulfillment.Application;

internal sealed partial class PartnerOrders
{
    async Task<IResult> PlanOrder(string id, PlanningUpdate input, ClaimsPrincipal user, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "planning")) return Results.StatusCode(403);
        if (!input.Valid) return Results.BadRequest();

        await using var db = await database.OpenConnectionAsync(ct);
        await using var tx = await db.BeginTransactionAsync(ct);
        await using var read = new NpgsqlCommand("""
            SELECT partner, external_id, plan_revision, plan_patch
            FROM partner_orders WHERE order_id=$1 FOR UPDATE
            """, db, tx);
        read.Parameters.AddWithValue(id);
        var patch = input.Patch();
        await using (var row = await read.ExecuteReaderAsync(ct))
        {
            if (!await row.ReadAsync(ct)) return Results.NotFound();
            if (row.GetString(0) != input.Partner || row.GetString(1) != input.ExternalId)
                return Results.Conflict();
            var current = row.GetInt32(2);
            if (input.Revision == current && row.GetString(3) != patch) return Results.Conflict();
            if (input.Revision <= current) return Results.NoContent();
        }

        // NULL leaves a contribution alone. Empty text withdraws it.
        await using var write = new NpgsqlCommand("""
            UPDATE partner_orders SET plan_revision=$2, plan_patch=$3,
                plan_date=coalesce($4,plan_date), plan_note=coalesce($5,plan_note)
            WHERE order_id=$1
            """, db, tx);
        write.Parameters.AddWithValue(id);
        write.Parameters.AddWithValue(input.Revision);
        write.Parameters.AddWithValue(patch);
        write.Parameters.Add(new NpgsqlParameter<string?> { TypedValue = input.WithdrawDate ? "" : input.RequestedShipDate });
        write.Parameters.Add(new NpgsqlParameter<string?> { TypedValue = input.WithdrawNote ? "" : input.DeliveryNote });
        await write.ExecuteNonQueryAsync(ct);
        await tx.CommitAsync(ct);
        return Results.NoContent();
    }
}
