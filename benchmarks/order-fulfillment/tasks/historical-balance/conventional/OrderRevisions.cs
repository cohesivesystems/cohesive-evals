using Npgsql;
using System.Security.Claims;

namespace Fulfillment.Application;

internal static partial class Audit
{
    internal static async Task<IResult> Revision(string id, int revision, ClaimsPrincipal user,
        NpgsqlDataSource database, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        if (revision < 0) return Results.NotFound();

        // Position is global. The ordinal within this order includes its opening row.
        await using var query = database.CreateCommand("""
            SELECT status, held, remaining, released, cancelled,
                   (SELECT CASE WHEN count(*) = 1 THEN min(quantity) END
                    FROM reservations WHERE order_id = $1)
            FROM order_history WHERE order_id = $1
            ORDER BY position OFFSET $2 LIMIT 1
            """);
        query.Parameters.AddWithValue(id);
        query.Parameters.AddWithValue(revision);
        await using var row = await query.ExecuteReaderAsync(ct);
        if (!await row.ReadAsync(ct)) return Results.NotFound();
        if (row.IsDBNull(5)) return Results.Conflict();
        var state = Read(row);
        var shipped = row.GetInt32(5) - state.Remaining - state.Cancelled;
        return Results.Ok(new { id, revision, state.Status, state.Held, state.Remaining,
            state.Released, shipped, state.Cancelled });
    }
}
