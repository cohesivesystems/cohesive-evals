using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Transitions.Assurance;
using Fulfillment.Application;

// Test a copy of the actual declarations with no database, provider or hosted service.
var domain = new FulfillmentDomain();
var provider = new PaymentSettlementProcessor(domain);
var capture = provider.CaptureEffect;
var refund = provider.RefundEffect;
var recordCapture = TransitionAssurance.Prepare(domain.SettlementTransitions.RecordCapture);
var recordRefund = TransitionAssurance.Prepare(domain.SettlementTransitions.RecordRefund);

// Independent contract table. A full refund presupposes both a request and a confirmed capture.
const EntityRequestStatus ready = EntityRequestStatus.Ready;
const EntityRequestStatus recorded = EntityRequestStatus.Recorded;
const EntityRequestStatus absent = EntityRequestStatus.NotRequested;
const EntityRequestStatus waiting = EntityRequestStatus.Waiting;
var states = new[]
{
    (Requested: false, Capture: "",  Refund: "",  First: ready,    Second: absent),
    (Requested: true,  Capture: "",  Refund: "",  First: ready,    Second: waiting),
    (Requested: false, Capture: "c", Refund: "",  First: recorded, Second: absent),
    (Requested: true,  Capture: "c", Refund: "",  First: recorded, Second: ready),
    (Requested: true,  Capture: "c", Refund: "r", First: recorded, Second: recorded)
};
foreach (var (requested, captured, refunded, first, second) in states)
{
    var before = new PaymentSettlement("order", "local", "auth", "ck", "rk", requested, captured, refunded);
    var row = ObservationValue.FromObject(before);
    if (capture.Definition.Inspect(row) != first || refund.Definition.Inspect(row) != second)
        throw new InvalidOperationException($"Eligibility mismatch for {before}.");
    if (first == ready && capture.Prepare(row) != ("ck", new CapturePayment("auth")))
        throw new InvalidOperationException("Capture must name the original authorization.");
    if (second == ready && refund.Prepare(row) != ("rk", new RefundPayment("c")))
        throw new InvalidOperationException("Refund must name the confirmed capture.");

    foreach (var reference in new[] { "", "confirmed" })
    {
        var mayCapture = first == ready && reference != "";
        var mayRefund = second == ready && reference != "";
        var c = recordCapture.Execute(before, new(reference), new("capture"));
        var r = recordRefund.Execute(before, new(reference), new("refund"));
        if (c.Outcome != mayCapture || c.State != (mayCapture ? before with { CaptureReference = reference } : before)
            || r.Outcome != mayRefund || r.State != (mayRefund ? before with { RefundReference = reference } : before))
            throw new InvalidOperationException($"Receipt decision or state mismatch for {before}.");
    }
}
Console.WriteLine("5 states, 10 eligibility checks, 20 receipt transitions passed.");
