using Cohesive.Storage;
using System.Security.Claims;

namespace Fulfillment.Application;

internal sealed class OrderPreview(EntityHistory<Order> history, OrderTransitions transitions)
{
    const int MaxSteps = 8;
    readonly HistoricalSimulation<Order, PreviewCommand> simulation = history
        .Simulation<PreviewCommand>((partition, id) => new Order(id, partition), step => step.Operation, MaxSteps)
        .Command("ship", transitions.Ship, step => new(step.Quantity))
        .Command("release-quantity", transitions.ReleaseQuantity, step => new(step.Quantity));

    public async Task<IResult> Run(string id, int revision, PreviewCommand[] plan,
        ClaimsPrincipal user, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        if (plan.Length is < 1 or > MaxSteps || plan.Any(step => step is not { Quantity: > 0 } || !simulation.Supports(step)))
            return Results.BadRequest();

        const string partition = FulfillmentStoragePolicy.LocalPartition;
        var trace = await simulation.RunAsync(partition, id, revision, plan, ct);
        if (trace is null) return Results.NotFound();
        var decisions = trace.Select(step => new PreviewDecision(step.IsAccepted, ShippingState.From(step.State)));
        return Results.Ok(decisions);
    }
}
