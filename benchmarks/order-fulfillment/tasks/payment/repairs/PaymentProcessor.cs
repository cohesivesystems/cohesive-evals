using System.Net;
using Cohesive.Integrations.Authoring;

namespace Fulfillment.Application;

internal sealed record AuthorizedPayment(string Reference);
internal sealed record DeclinedPayment(string Code);
internal sealed class PaymentProcessor : IntegrationModel<PaymentIntent>
{
    public RequestHandle<PaymentIntent,AuthorizedPayment> Authorize { get; }

    public PaymentProcessor() : base("fulfillment/payment","1")
    {
        var recovery = Recovery("payment-recovery").StableRequestIdentity().ReconcileAmbiguousOutcomes()
            .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1));
        Authorize = Request<PaymentIntent>("authorize").Result<AuthorizedPayment>("authorized")
            .Failure<DeclinedPayment>("declined").Recovery(recovery);
    }

    public static IdempotentJsonRequest<PaymentIntent,ProviderDecision<AuthorizedPayment,DeclinedPayment>> Bind(HttpClient client) =>
        new PaymentProcessor().Authorize.BindIdempotentJson<DeclinedPayment>(client, "authorizations",
            "authorizations/by-key", "declined", HttpStatusCode.UnprocessableEntity);
}
