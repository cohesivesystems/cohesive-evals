using Cohesive.Execution;
using Cohesive.Storage;
using Cohesive.Transitions.Execution;
using System.Security.Claims;

namespace Fulfillment.Application;

internal sealed class OrderPreview(EntityHistory<Order> history, OrderTransitions transitions)
{
    readonly OfflineTransition<Order, OrderQuantity, ReleaseOutcome> release =
        OfflineTransition.Prepare(transitions.ReleaseQuantity);
    readonly OfflineTransition<Order, OrderQuantity, ShipOutcome> ship =
        OfflineTransition.Prepare(transitions.Ship);

    public async Task<IResult> Run(string id, int revision, PreviewCommand[] plan,
        ClaimsPrincipal user, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        if (plan.Length is < 1 or > 8 || plan.Any(step => step is not { IsValid: true }))
            return Results.BadRequest();

        const string partition = FulfillmentStoragePolicy.LocalPartition;
        var past = await history.AtRevisionAsync(partition, id, revision, ct);
        if (past is null) return Results.NotFound();
        var order = new Order(id, partition, past.LastChange(x => x.Status).After,
            past.LastChange(x => x.ShippingHold).After, past.LastChange(x => x.Remaining).After,
            past.LastChange(x => x.Released).After, CancelledUnits: past.LastChange(x => x.CancelledUnits).After);

        var decisions = new List<PreviewDecision>(plan.Length);
        foreach (var step in plan)
        {
            var input = new OrderQuantity(step.Quantity);
            var invocation = new ActivationId($"preview/{decisions.Count}");
            var result = step.Operation == "ship"
                ? Project(ship.Execute(order, input, invocation))
                : Project(release.Execute(order, input, invocation));
            order = result.State;
            decisions.Add(new(result.Accepted, ShippingState.From(order)));
        }
        return Results.Ok(decisions);
    }

    static (bool Accepted, Order State) Project<T>(OfflineTransitionResult<Order, T> result) =>
        (result.IsAccepted, result.State);
}
