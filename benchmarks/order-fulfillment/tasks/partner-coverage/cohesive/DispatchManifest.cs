using Cohesive.Integrations;

namespace Fulfillment.Application;

internal static class DispatchManifest
{
    public static void Map(WebApplication app)
    {
        if (app.Configuration["Coverage:Manifest"] is null) return;
        app.MapGet("/partners/{partner}/coverage", async (string partner, HttpContext http,
            ICursorCoverageReader reader, TimeProvider clock, CancellationToken ct) =>
        {
            var manifest = http.RequestServices.GetKeyedService<CursorCoverage>(partner);
            if (manifest is null) return Results.NotFound();
            var report = await reader.ReadAsync(manifest, clock.GetUtcNow(), ct);
            if (report is null) return Results.StatusCode(503);
            return Results.Ok(new
            {
                partner, report.Announced, report.Processed, report.Covered,
                report.Through, report.LagSeconds, report.Unresolved
            });
        }).RequireAuthorization("ingestion.review");
    }
}
