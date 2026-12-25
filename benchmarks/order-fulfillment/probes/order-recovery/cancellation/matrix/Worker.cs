using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using Cohesive.Storage.Processes;
using Npgsql;

static class Worker
{
    static void Emit(object value) => Console.WriteLine(JsonSerializer.Serialize(value));

    public static async Task Run(string host, string endpoint, string order, string role, long accepted)
    {
        var context = OperationContext.Create();
        var model = new Shipping();
        var start = model.Start(order, new DateTimeOffset(accepted, TimeSpan.Zero));
        var instance = start.Request.InitialContinuation;
        using var client = new HttpClient { BaseAddress = new Uri(endpoint), Timeout = TimeSpan.FromSeconds(40) };
        var remote = new Remote(model.Plan, client, order, role == "start");
        await using var db = NpgsqlDataSource.Create(
            $"Host={host};Database=postgres;Username=postgres;Password=fixture-only");
        var store = new PostgresProcessDurableStore(db, new("orders"));
        await store.EnsureCreatedAsync(context);
        var runtime = new ProcessDurableRuntime(store, model,
            new($"worker-{Environment.ProcessId}", TimeSpan.FromSeconds(3)), model.Bindings,
            operationAdapterResolver: new DurableOperationAdapterCatalog([remote]));

        Task<ProcessDurableActivationResult> Drive(int cycles = 64) =>
            runtime.RunRequestsAsync(context, model.Plan, start, maximumCycles: cycles);

        var running = Drive(order == "queued" && role == "start" ? 3 : 64);
        if (role == "start")
        {
            if (order == "queued")
                await running;
            else
            {
                var waiting = client.GetAsync($"waiting/{order}");
                if (await Task.WhenAny(waiting, running) == running)
                    throw new InvalidDataException($"Authorization never started: {(await running).Disposition}");
                using var ready = await waiting;
                ready.EnsureSuccessStatusCode();
            }

            // The authorization is now either in flight or awaiting inbox
            // consumption. Send semantic cancellation to the owning runtime.
            var before = await store.LoadAsync(context, instance.ProcessInstanceId)
                ?? throw new InvalidDataException("Missing order before cancellation");
            var control = before.Checkpoint.Control;
            var command = new CancelProcessCommand(ProcessControlCommand.CurrentSchemaVersion,
                new(new($"cancel/{order}"), new($"cancel/{order}"), instance.ProcessInstanceId,
                    start.Request.Context.Authorization, context.UtcNow, model.Plan.Document.Metadata.Provenance),
                new(instance, control.Revision), new("buyer.cancel"));
            var activation = new ProcessActivationContext(start.Request.Context.Authorization.AuthorityScope,
                new(order), new(InteractionDurabilityDemand.Durable, InteractionVisibilityDemand.AfterOriginCommit),
                model.Plan.Document.Metadata.Provenance);
            var cancel = await runtime.CancelAsync(context, model.Plan, command, activation);
            var repeated = await runtime.CancelAsync(context, model.Plan, command, activation);
            var pending = await store.LoadAsync(context, instance.ProcessInstanceId)
                ?? throw new InvalidDataException("Missing cancellation");
            var payment = before.Checkpoint.DurableOperations.Single(op =>
                op.Request.Contract.Definition.DefinitionId.Value == "authorize");
            Emit(new
            {
                payment = payment.Status.ToString(), prior = before.Revision.Ordinal,
                pending = pending.Checkpoint.Continuation.OutstandingRequests
                    .Select(r => r.Contract.Definition.DefinitionId.Value).ToArray(),
                queued = before.Checkpoint.Inbox.Count(item => item.Receipt is null),
                decision = cancel.Disposition.ToString(), duplicate = repeated.Disposition.ToString(),
                revision = cancel.Snapshot?.Revision.Ordinal, stored = pending.Revision.Ordinal,
                mode = pending.Checkpoint.Control.Mode.ToString(),
                phase = pending.Checkpoint.Continuation.CancellationFinalization?.Phase.ToString()
            });
            using var ack = await client.PostAsync($"cancelled/{order}", null);
            ack.EnsureSuccessStatusCode();
            if (order == "queued") running = Drive();
        }
        var result = await running;
        List<string> steps = [];
        for (int i = 0; i < 5 && result.Disposition == ProcessDurableRuntimeDisposition.Unsupported; i++)
        {
            var pending = result.Snapshot?.Checkpoint.DurableOperations.SingleOrDefault(op =>
                op.Status is DurableOperationStatus.ReconciliationRequired or DurableOperationStatus.RetryEligible);
            if (pending == null) break;
            steps.Add($"{pending.Request.Contract.Definition.DefinitionId.Value}/{pending.Status}");
            result = await Drive();
        }
        steps.Add(result.Disposition.ToString());
        var state = result.Snapshot?.Checkpoint
            ?? throw new InvalidDataException($"{order} {role}: {result.Disposition} {string.Join(", ", result.Diagnostics)}");
        var proof = state.InspectCompensation(model.Plan);
        Emit(new
        {
            steps, mode = state.Control.Mode.ToString(), terminal = proof.Terminal.ToString(),
            phase = proof.Cancellation?.ToString(), intervention = proof.RequiresIntervention,
            command = state.Continuation.CancellationFinalization?.Intent.CommandId?.Value,
            bound = proof.Definition == model.Plan.DefinitionReference && proof.Continuation == instance &&
                state.Activations.All(a => a.Evidence.Definition == model.Plan.DefinitionReference),
            activations = state.Activations.Length,
            trace = state.Activations[^1].Evidence.Trace[^1].Kind.ToString(),
            replies = state.Inbox.Length, consumed = state.Inbox.Count(item => item.Receipt != null),
            operations = state.DurableOperations.ToDictionary(op => op.Request.Contract.Definition.DefinitionId.Value,
                op => new { status = op.Status.ToString(), attempts = op.Attempts.Length,
                    lookups = op.Reconciliations.Length }),
            effects = proof.Effects.ToDictionary(e => e.Forward.Contract.Definition.DefinitionId.Value,
                e => new { forward = e.Forward.Status.ToString(), trigger = e.Trigger.ToString(),
                    status = e.Status.ToString(), correction = e.Correction?.Contract.Definition.DefinitionId.Value,
                    receipt = e.Correction?.Status.ToString() })
        });
    }
}
