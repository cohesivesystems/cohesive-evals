// Registration only, using the frozen MCP application's public completion transitions.
// No transport is bound and no provider is called.
using Cohesive.Integrations.Authoring;
using Fulfillment.Application;

var domain = new FulfillmentDomain();
var processor = new Processor();
var settlement = domain.PaymentSettlements;
var transitions = domain.SettlementTransitions;

_ = settlement.RequestEffect(processor.Capture,
    key: row => row.CaptureKey, input: row => new(row.AuthorizationReference),
    record: transitions.CompleteCapture, receipt: row => row.CaptureReference,
    reference: receipt => receipt.Reference);
Console.WriteLine("Capture effect registered.");

try
{
    _ = settlement.RequestEffect(processor.Refund,
        key: row => row.RefundKey, input: row => new(row.CaptureReference),
        record: transitions.CompleteRefund, receipt: row => row.RefundReference,
        reference: receipt => receipt.Reference);
}
catch (NotSupportedException ex) when (ex.Message.Contains("combines state and input", StringComparison.Ordinal))
{
    Console.WriteLine(ex.Message);
    return;
}
throw new InvalidOperationException("Recheck mixed state and receipt guard support.");

public sealed record Capture(string AuthorizationReference);
public sealed record Refund(string CaptureReference);

sealed class Processor : IntegrationModel<Capture>
{
    public RequestHandle<Capture, CaptureReceipt> Capture { get; }
    public RequestHandle<Refund, RefundReceipt> Refund { get; }

    public Processor() : base("settlement-probe", "1")
    {
        Capture = Request<Capture>("capture").Result<CaptureReceipt>("captured")
            .Recovery(Recovery("capture-key").StableRequestIdentity().ReconcileAmbiguousOutcomes()
                .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1)));
        Refund = Request<Refund>("refund").Result<RefundReceipt>("refunded")
            .Recovery(Recovery("refund-key").StableRequestIdentity().ReconcileAmbiguousOutcomes()
                .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1)));
    }
}
