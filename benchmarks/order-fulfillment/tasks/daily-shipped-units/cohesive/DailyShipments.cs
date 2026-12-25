using Cohesive.Adapters.Postgres;
using System.Security.Claims;

namespace Fulfillment.Application;

internal static class DailyShipments
{
    internal static async Task<IResult> Read(ClaimsPrincipal user, PostgresDailyEventTotals totals, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        var rows = await totals.ReadAsync(FulfillmentStoragePolicy.LocalPartition, cancellationToken: ct);
        return Results.Ok(rows.Select(row => new { row.Day, Units = row.Total }));
    }
}
