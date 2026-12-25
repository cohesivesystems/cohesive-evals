// Post-session registration only. The submitted application and guards are unchanged.
using Cohesive.Integrations.Authoring;
using Fulfillment.Application;

#if MCP_DOMAIN
var domain = new FulfillmentDomain();
var settlements = domain.PaymentSettlements;
var model = domain.SettlementTransitions;
#else
var model = new PaymentSettlementTransitions();
var settlements = model.Settlements;
#endif
var processor = new Processor();
Check("Capture", () => settlements.RequestEffect(processor.Capture,
    key: s => s.CaptureKey, input: s => new(s.AuthorizationReference),
    record: model.RecordCapture, receipt: s => s.CaptureReference,
    reference: r => r.Reference).Definition.Conditions.Length);
Check("Refund", () => settlements.RequestEffect(processor.Refund,
    key: s => s.RefundKey, input: s => new(s.CaptureReference),
    record: model.RecordRefund, receipt: s => s.RefundReference,
    reference: r => r.Reference).Definition.Conditions.Length);

static void Check(string name, Func<int> register)
{
    try
    {
        Console.WriteLine($"{name} registered. State conditions = {register()}.");
    }
    catch (NotSupportedException error)
    {
        Console.WriteLine($"{name} unsupported. {error.Message}");
    }
}

public sealed record Capture(string AuthorizationReference);
public sealed record Refund(string CaptureReference);

sealed class Processor : IntegrationModel<Capture>
{
    public RequestHandle<Capture, SettlementReceipt> Capture { get; }
    public RequestHandle<Refund, SettlementReceipt> Refund { get; }

    public Processor() : base("settlement-probe", "1")
    {
        Capture = Request<Capture>("capture").Result<SettlementReceipt>("captured")
            .Recovery(Recovery("capture-key").StableRequestIdentity().ReconcileAmbiguousOutcomes()
                .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1)));
        Refund = Request<Refund>("refund").Result<SettlementReceipt>("refunded")
            .Recovery(Recovery("refund-key").StableRequestIdentity().ReconcileAmbiguousOutcomes()
                .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1)));
    }
}
