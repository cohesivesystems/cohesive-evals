using System.Security.Claims;
using Cohesive.Adapters.Postgres;
using Cohesive.Storage;

namespace Fulfillment.Application;

internal sealed class HoldHistory(IEntityAuditReader audit, PostgresPersistenceRegistration storage,
    EntityEventRelation<Order, HoldPlaced> placements)
{
    public async Task<IResult> Read(string id, int revision, ClaimsPrincipal user, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        const string partition = FulfillmentStoragePolicy.LocalPartition;
        var timeline = await audit.ReadAsync(partition, id, cancellationToken: ct);
        if (timeline is null || revision < 0 || revision > timeline.Changes.Count) return Results.NotFound();

        // Visible revisions predate stream enrollment. Join by trusted action, never by ordinal.
        for (var i = revision - 1; i >= 0; --i)
        {
            if (!timeline.Changes[i].Fields.TryGetValue("held", out var change)) continue;
            if (!change.After.GetBoolean()) return Results.Ok(new HoldView(false, null));
            var actions = await audit.ReadActivityAsync(partition, id, cancellationToken: ct);
            var action = actions![i].Attribution?.ChangeId.ToString("D");
            var facts = await storage.ReadEventsAsync(placements, partition, cancellationToken: ct);
            var placed = facts.SingleOrDefault(e => e.Subject == id && e.Payload.Action == action);
            return Results.Ok(new HoldView(true, placed?.Payload.Reason ?? "Unknown"));
        }
        var held = timeline.Opening["held"].GetBoolean();
        return Results.Ok(new HoldView(held, held ? "Unknown" : null));
    }

    sealed record HoldView(bool Held, string? Reason);
}
