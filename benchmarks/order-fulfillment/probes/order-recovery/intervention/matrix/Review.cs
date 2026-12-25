using System.Net;
using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using Cohesive.Storage.Processes;

static class Review
{
    public static async Task Run(OperationContext context, Shipping model, ProcessDurableRuntime runtime,
        PostgresProcessDurableStore store, HttpClient client, ProcessInstanceId instance, string order, string role)
    {
        var before = await store.LoadAsync(context, instance) ?? throw new InvalidDataException("Missing order");
        var operation = before.Checkpoint.DurableOperations.Single(op => op.Reconciliations.Length != 0);
        var action = operation.Request.Contract.Definition.DefinitionId.Value;
        var intent = DurableOperationReferenceExecutor.GetRecoveryIntent(operation);
        if (operation.Reconciliations.Single().Observation is not DurableOperationUnresolved unresolved ||
            unresolved.Detail?.Value?.String != "provider-offline")
            throw new InvalidDataException("Missing unresolved provider lookup");

        RequestTerminalOutcome outcome;
        var ticket = Shipping.Text($"operator/{order}/{action}");
        if (role == "replay")
        {
            var saved = operation.Acknowledgement ?? throw new InvalidDataException("Missing operator decision");
            if (saved.AdapterEvidence != ticket || saved.RecoveryIdentity == null)
                throw new InvalidDataException("Missing operator evidence");
            outcome = saved.Outcome;
        }
        else
        {
            if (intent?.Identity.Requirement != DurableOperationRecoveryRequirement.Escalate)
                throw new InvalidDataException("Missing escalation");
            using var audit = new HttpRequestMessage(HttpMethod.Get, $"audit/{order}/{action}");
            audit.Headers.Add("Idempotency-Key", intent.DeduplicationKey.IdempotencyKey.Value);
            audit.Headers.Add("X-Worker", Environment.ProcessId.ToString());
            using var response = await client.SendAsync(audit);
            if (role == "probe")
            {
                if (response.StatusCode != HttpStatusCode.ServiceUnavailable)
                    throw new InvalidDataException("Provider recovered prematurely");
                return;
            }
            var body = await response.Content.ReadAsStringAsync();
            outcome = response.StatusCode switch
            {
                HttpStatusCode.OK when body == $"{order}/{action}" =>
                    new RequestResultOutcome(new("committed"), Shipping.Text(body)),
                HttpStatusCode.Conflict when body == "declined" =>
                    new RequestFailureOutcome(new("refused"), Shipping.Text(body)),
                _ => throw new InvalidDataException("No verified provider decision")
            };
        }
        var identity = intent?.Identity ?? operation.Acknowledgement!.RecoveryIdentity!;
        Task<ProcessDurableOperationResult> Decide(DurableOperationRecoveryIdentity key, PortableValue evidence) =>
            runtime.ResolveEscalationAsync(context, model.Plan, instance, key, outcome, evidence);
        var stale = await Decide(new(identity.OperationId, identity.SourceAttemptId,
            new(identity.SourceFence.Value + 1), identity.Requirement), ticket);
        var decision = await Decide(identity, ticket);
        var duplicate = await Decide(identity, ticket);
        var conflict = await Decide(identity, Shipping.Text("different-ticket"));
        var savedDecision = decision.Operation?.Acknowledgement;
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            action, evidence = savedDecision?.AdapterEvidence?.Value?.String,
            outcome = savedDecision?.Outcome.Value.Value?.String,
            bound = savedDecision?.RecoveryIdentity == identity && savedDecision?.Outcome == outcome,
            prior = before.Revision.Ordinal, stale = stale.Disposition.ToString(), initial = stale.Snapshot?.Revision.Ordinal,
            decision = decision.Disposition.ToString(), revision = decision.Snapshot?.Revision.Ordinal,
            duplicate = duplicate.Disposition.ToString(), repeated = duplicate.Snapshot?.Revision.Ordinal,
            conflict = conflict.Disposition.ToString(), last = conflict.Snapshot?.Revision.Ordinal
        }));
    }
}
