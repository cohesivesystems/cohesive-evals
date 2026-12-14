using System.Net;
using Cohesive.Integrations.Authoring;
using Decision = Cohesive.Integrations.Authoring.ProviderDecision<Receipt, Refusal>;

public sealed class Solution : IntegrationModel<HoldRequest>
{
    readonly RequestHandle<HoldRequest, Receipt> hold;
    Solution() : base("warehouse", "1")
    {
        hold = Request<HoldRequest>("hold").Result<Receipt>("held").Failure<Refusal>("short")
            .Recovery(Recovery("keyed").StableRequestIdentity().ReconcileAmbiguousOutcomes()
                .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1)));
    }

    public static async Task<string> Hold(HttpClient client, string key, HoldRequest request)
    {
        var supplier = new Solution().hold.BindIdempotentJson<Refusal>(client, "holds", "holds/by-key",
            "short", HttpStatusCode.UnprocessableEntity);
        return await supplier.ExecuteAsync(key, request) switch
        {
            Decision.Accepted ok => ok.Receipt.Id,
            Decision.Rejected rejection => rejection.Reason.Code,
            _ => throw new InvalidOperationException()
        };
    }
}
