using Npgsql;
using System.Security.Claims;

namespace Fulfillment.Application;

internal static class DailyShipments
{
    internal static async Task<IResult> Read(ClaimsPrincipal user, NpgsqlDataSource db, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        await using var query = db.CreateCommand("SELECT day, units FROM daily_shipped ORDER BY day");
        await using var rows = await query.ExecuteReaderAsync(ct);
        var totals = new List<DailyTotal>();
        while (await rows.ReadAsync(ct))
            totals.Add(new(rows.GetFieldValue<DateOnly>(0), rows.GetInt64(1)));
        return Results.Ok(totals);
    }

    sealed record DailyTotal(DateOnly Day, long Units);
}
