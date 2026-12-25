using Cohesive.Storage;
using System.Security.Claims;

namespace Fulfillment.Application;

internal static class DeliveryPolicy
{
    static readonly FieldReconciliation<AcceptedOrder, string> Date =
        new FieldReconciliation<AcceptedOrder, string>("requestedShipDate", "date/v1", absent: "")
            .PreferOverride("operator", x => x.RequestedShipDate, x => x.ProtectedBy)
            .Prefer("planning", x => x.PlanDate, x => x.PlanDateRevision)
            .Prefer("partner", x => x.PartnerDate, x => x.PartnerDateRevision);

    static readonly FieldReconciliation<AcceptedOrder, string> Note =
        new FieldReconciliation<AcceptedOrder, string>("deliveryNote", "note/v1", absent: "")
            .Prefer("partner", x => x.DeliveryNote, x => x.PartnerNoteRevision)
            .Prefer("planning", x => x.PlanNote, x => x.PlanNoteRevision);

    public static Delivery Resolve(AcceptedOrder order) =>
        new(Date.Resolve(order).Winner?.Value ?? "", Note.Resolve(order).Winner?.Value ?? "", order.ProtectedBy);

    // A renewed promise is a new action even when both the operator and the date match.
    public static EntityAudit<AcceptedOrder> Capture(EntityAudit<AcceptedOrder> audit) =>
        Note.Capture(Date.Capture(audit)).Field(x => x.OverrideId);

    public static void Map(WebApplication app, IEntityAuditReader reader)
    {
        app.MapGet("/orders/{id}/delivery/explanation",
            async (string id, int? at, ClaimsPrincipal user, CancellationToken ct) =>
            {
                if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
                var cut = await ReconciliationSnapshot.ReadAsync(reader, FulfillmentStoragePolicy.LocalPartition,
                    id, at, cancellationToken: ct);
                if (cut is null) return Results.NotFound();
                return Results.Ok(new { cut.Revision, date = Date.Explain(cut), note = Note.Explain(cut) });
            });
    }
}
