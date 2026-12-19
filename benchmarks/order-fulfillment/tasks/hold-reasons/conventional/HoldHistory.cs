using System.Security.Claims;
using Npgsql;

namespace Fulfillment.Application;

internal sealed record HoldRequest(string? Reason);

internal static class HoldHistory
{
    public static async Task<IResult> Read(string id, int revision, ClaimsPrincipal user,
        NpgsqlDataSource database, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        if (revision < 0) return Results.NotFound();
        await using var query = database.CreateCommand("""
            WITH changes AS (
                SELECT position, held, lag(held, 1, false) OVER (ORDER BY position) AS prior,
                       attribution->>'ChangeId' AS action
                FROM order_history WHERE order_id = $1
            ), selected AS (
                SELECT position, held FROM changes ORDER BY position OFFSET $2 LIMIT 1
            )
            SELECT s.held, CASE WHEN s.held THEN coalesce(e.hold->>'reason', 'Unknown') END
            FROM selected s
            LEFT JOIN order_recovery e ON e.subject = $1 AND e.hold->>'action' = (
                SELECT action FROM changes WHERE position <= s.position AND held AND NOT prior
                ORDER BY position DESC LIMIT 1)
            """);
        query.Parameters.AddWithValue(id);
        query.Parameters.AddWithValue(revision);
        await using var row = await query.ExecuteReaderAsync(ct);
        if (!await row.ReadAsync(ct)) return Results.NotFound();
        return Results.Ok(new { held = row.GetBoolean(0), reason = row.IsDBNull(1) ? null : row.GetString(1) });
    }
}
