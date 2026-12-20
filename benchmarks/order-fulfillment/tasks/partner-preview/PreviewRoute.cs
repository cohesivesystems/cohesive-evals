using System.Security.Claims;

namespace Fulfillment.Application;

internal static class PreviewRoute
{
    internal static void Map(WebApplication app,
        Func<string[], int?[], DateTimeOffset, CancellationToken, Task<IResult>> preview)
    {
        var ids = WarehouseRoster.North(app.Configuration);
        app.MapGet("/warehouses/{warehouse}/delivery-policy/preview",
            async (string warehouse, long asOf, string? at, ClaimsPrincipal user, CancellationToken ct) =>
            {
                if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
                if (warehouse != "north" || ids.Length == 0) return Results.NotFound();
                if (asOf is < 0 or > 253402300799) return Results.BadRequest();
                var revisions = new int?[ids.Length];
                if (at is not null)
                {
                    var pins = at.Split(',');
                    if (pins.Length != ids.Length) return Results.BadRequest();
                    for (int i = 0; i < pins.Length; ++i)
                    {
                        if (!int.TryParse(pins[i], out int revision) || revision < 0) return Results.BadRequest();
                        revisions[i] = revision;
                    }
                }
                return await preview(ids, revisions, DateTimeOffset.FromUnixTimeSeconds(asOf), ct);
            });
    }
}
