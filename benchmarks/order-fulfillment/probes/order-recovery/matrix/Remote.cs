using Cohesive.Prelude;
using System.Diagnostics;
using System.Net;
using Cohesive.Execution;
using Cohesive.Processes.Compilation;
using Cohesive.Processes.IR;

// The worker talks only to the HTTP endpoint. Only the service owns the effect ledger.
sealed class Remote(CompiledProcessPlan plan, HttpClient client, bool crash) : IDurableOperationAdapter
{
    public long HttpTicks { get; private set; }

    public DurableOperationAdapterCapabilities Capabilities { get; } = new(
        DurableOperationIdempotencyEvidence.TargetDeduplication,
        DurableOperationReconciliationCapability.Supported,
        [.. plan.Definition.Nodes.OfType<RequestProcessNode>().Select(n => n.Contract).Distinct()]);

    static RequestResultOutcome Receipt(string receipt) => new(new("committed"), Shipping.Text(receipt));

    async Task<(HttpStatusCode Code, string Body)> Call(HttpMethod method, RequestEnvelope request,
        DurableOperationDeduplicationKey key)
    {
        var order = request.Payload.Value.GetValueOrDefault().String;
        string action = request.Contract.Definition.DefinitionId.Value;
        using var message = new HttpRequestMessage(method, $"{order}/{action}");
        message.Headers.Add("Idempotency-Key", key.IdempotencyKey.Value);
        long start = Stopwatch.GetTimestamp();
        using var response = await client.SendAsync(message);
        var body = await response.Content.ReadAsStringAsync();
        HttpTicks += Stopwatch.GetTimestamp() - start;
        if (response.IsSuccessStatusCode && body != $"{order}/{action}")
            throw new InvalidDataException("Receipt belongs to a different action or order");
        return (response.StatusCode, body);
    }

    public async ValueTask<DurableOperationAttemptObservation> ExecuteAsync(
        OperationContext context, DurableOperationInvocation invocation)
    {
        var (code, body) = await Call(HttpMethod.Post, invocation.Request, invocation.DeduplicationKey);
        if (code == HttpStatusCode.GatewayTimeout)
            return new DurableOperationFailureObservation(new(DurableOperationFailurePhase.InCall,
                DurableOperationEffectEvidence.Ambiguous, DurableOperationFailureDisposition.Retryable, "gateway-timeout"));
        if (code != HttpStatusCode.OK) throw new InvalidDataException($"Unexpected service response {code}");
        // Abrupt exit after the provider has committed but before the runtime sees its receipt.
        if (crash && invocation.Request.Contract.Definition.DefinitionId.Value == "authorize")
            Environment.Exit(77);
        return new DurableOperationOutcomeObservation(Receipt(body));
    }

    public async ValueTask<DurableOperationReconciliationObservation> ReconcileAsync(
        OperationContext context, DurableOperationReconciliationRequest request)
    {
        var (code, body) = await Call(HttpMethod.Get, request.Request, request.DeduplicationKey);
        return code switch
        {
            HttpStatusCode.OK => new DurableOperationReconciledOutcome(Receipt(body)),
            HttpStatusCode.NotFound => new DurableOperationConfirmedNotExecuted(),
            _ => throw new InvalidDataException($"Unexpected lookup response {code}")
        };
    }
}
