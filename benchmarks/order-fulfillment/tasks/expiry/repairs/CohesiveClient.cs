using System.Net;
using System.Text.Json;
using Cohesive.Integrations.Authoring;

namespace Fulfillment.Application;

internal sealed record ReplacementFailure(string Reason);
internal sealed class ReplacementPolicy : IntegrationModel<ExpiryNotice>
{
    public RequestHandle<ExpiryNotice,PartnerReceipt> Replace { get; }
    public ReplacementPolicy() : base("partner/replacement", "1")
    {
        var recovery = Recovery("replay").StableRequestIdentity().ReconcileAmbiguousOutcomes()
            .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1));
        Replace = Request<ExpiryNotice>("replace").Result<PartnerReceipt>("reserved")
            .Failure<ReplacementFailure>("no-stock").Recovery(recovery);
    }
}

internal sealed class ReplacementClient(HttpClient client)
{
    readonly IdempotentJsonRequest<ExpiryNotice,ProviderDecision<PartnerReceipt,ReplacementFailure>> request =
        new ReplacementPolicy().Replace.BindIdempotentPost(client, "replacements", "no-stock",
            HttpStatusCode.UnprocessableEntity, new ReplacementFailure("NoStock"));

    public async Task<string?> Replace(PendingReplacement intent, CancellationToken ct) =>
        await request.ExecuteAsync(intent.Key, new(intent.Reference), ct) switch
        {
            ProviderDecision<PartnerReceipt,ReplacementFailure>.Accepted { Receipt.Reference: { } id }
                when !string.IsNullOrWhiteSpace(id) => id,
            ProviderDecision<PartnerReceipt,ReplacementFailure>.Rejected => null,
            _ => throw new JsonException("Missing replacement reference")
        };
}
