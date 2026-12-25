using Cohesive.Storage;
using System.Security.Claims;
using System.Text.Json;

namespace Fulfillment.Application;

internal static class OrderRevisions
{
    internal static async Task<IResult> Read(IEntityAuditReader audit, IFulfillmentBackend backend,
        string id, int revision, ClaimsPrincipal user, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        if (revision < 0) return Results.NotFound();

        var history = await audit.ReadAsync(FulfillmentStoragePolicy.LocalPartition, id, cancellationToken: ct);
        if (history is null || revision > history.Changes.Count) return Results.NotFound();
        var fields = new Dictionary<string, JsonElement>(history.Opening);
        foreach (var change in history.Changes.Take(revision))
            foreach (var (key, delta) in change.Fields)
                fields[key] = delta.After;

        // Only the fixed reservation quantity can be borrowed from the current view.
        if (await backend.GetDetails(id) is not { Reservations: [var reservation] }) return Results.Conflict();
        var remaining = fields["remaining"].GetInt32();
        var cancelled = fields["cancelled"].GetInt32();
        return Results.Ok(new
        {
            id, revision, status = fields["status"], held = fields["held"], remaining,
            released = fields["released"], shipped = reservation.Quantity - remaining - cancelled, cancelled
        });
    }
}
