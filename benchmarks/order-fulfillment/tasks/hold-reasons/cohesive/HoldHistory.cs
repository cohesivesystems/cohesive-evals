using System.Security.Claims;
using Cohesive.Storage;

namespace Fulfillment.Application;

internal sealed class HoldHistory(EntityHistory<Order> history, OrderTransitions changes)
{
    public async Task<IResult> Read(string id, int revision, ClaimsPrincipal user, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        var snapshot = await history.AtRevisionAsync(FulfillmentStoragePolicy.LocalPartition, id, revision, ct);
        if (snapshot is null) return Results.NotFound();

        var hold = snapshot.LastChange(order => order.ShippingHold);
        if (!hold.After) return Results.Ok(new HoldView(false, null));
        var placed = await hold.EventAsync(changes.Held, ct);
        return Results.Ok(new HoldView(true, placed?.Payload.Reason ?? "Unknown"));
    }

    sealed record HoldView(bool Held, string? Reason);
}
