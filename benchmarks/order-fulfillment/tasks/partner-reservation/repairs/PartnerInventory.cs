using Cohesive.Integrations.Authoring;

namespace Fulfillment.Application;

internal sealed record PartnerReceipt(string Reference);

internal sealed class PartnerInventory : IntegrationModel<PartnerIntent>
{
    public RequestHandle<PartnerIntent,PartnerReceipt> Reserve { get; }

    public PartnerInventory() : base("fulfillment/partner-inventory","1")
    {
        var retry = Recovery("reservation-recovery").StableRequestIdentity()
            .ReconcileAmbiguousOutcomes().ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1));
        Reserve = Request<PartnerIntent>("reserve").Result<PartnerReceipt>("reserved").Recovery(retry);
    }
}
