using Npgsql;
using System.Security.Claims;

namespace Fulfillment.Application;

internal static partial class Audit
{
    internal static async Task<IResult> Preview(string id, int revision, PreviewCommand[] plan,
        ClaimsPrincipal user, NpgsqlDataSource database, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        if (plan.Length is < 1 or > 8 || plan.Any(step => step is not { IsValid: true }))
            return Results.BadRequest();

        var (past, _) = await AtRevision(id, revision, database, ct);
        if (past is null) return Results.NotFound();
        var order = new Order(id, Enum.Parse<OrderStatus>(past.Status), past.Held, past.Remaining, past.Released);
        var decisions = new List<PreviewDecision>(plan.Length);
        foreach (var step in plan)
        {
            var command = step.Operation == "ship" ? OrderCommand.Ship : OrderCommand.ReleaseQuantity;
            var next = order.Apply(command, step.Quantity);
            order = next ?? order;
            decisions.Add(new(next is not null, ShippingState.From(order)));
        }
        return Results.Ok(decisions);
    }
}
