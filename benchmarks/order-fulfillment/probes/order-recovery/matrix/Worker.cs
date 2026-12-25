using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using System.Diagnostics;
using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Cohesive.Execution;
using Cohesive.Storage.Processes;
using Npgsql;

static class Worker
{
    public static async Task Run(string host, string endpoint, string mode, long accepted, int trial, int count)
    {
        var context = OperationContext.Create();
        var model = new Shipping();
        using var client = new HttpClient { BaseAddress = new Uri(endpoint), Timeout = TimeSpan.FromSeconds(10) };
        var remote = new Remote(model.Plan, client, mode == "crash");
        await using var db = NpgsqlDataSource.Create(
            $"Host={host};Database=postgres;Username=postgres;Password=fixture-only;Pooling=true");
        var postgres = new PostgresProcessDurableStore(db, new("orders"));
        await postgres.EnsureCreatedAsync(context);
        ProcessDurableRuntime Bind(IProcessDurableStore store) => new(store, model,
            new($"worker-{Environment.ProcessId}", TimeSpan.FromSeconds(3)), model.Bindings,
            operationAdapterResolver: new DurableOperationAdapterCatalog([remote]));

        async Task<object> Place(MeasuredStore store, ProcessDurableRuntime runtime, string order, bool replay)
        {
            var start = model.Start(order, mode == "measure" ? DateTimeOffset.UtcNow : new DateTimeOffset(accepted, TimeSpan.Zero));
            store.TakeCalls();
            var before = remote.HttpTicks;
            long bytes = GC.GetTotalAllocatedBytes(true);
            long begin = Stopwatch.GetTimestamp();
            var result = await runtime.RunRequestsAsync(context, model.Plan, start);
            // The SDK yields at recovery boundaries. Resume the original start
            // only for an outstanding operation with a defined next action.
            int resumes = 0;
            while (result.Disposition == ProcessDurableRuntimeDisposition.Unsupported &&
                   result.Snapshot?.Checkpoint.DurableOperations.Any(op => op.Status is
                       DurableOperationStatus.ReconciliationRequired or DurableOperationStatus.RetryEligible) == true &&
                   resumes < 3)
            {
                ++resumes;
                result = await runtime.RunRequestsAsync(context, model.Plan, start);
            }
            long elapsed = Stopwatch.GetTimestamp() - begin;
            long allocated = GC.GetTotalAllocatedBytes(true) - bytes;
            var calls = store.TakeCalls();
            var checkpoint = result.Snapshot?.Checkpoint;
            if (checkpoint?.Continuation.Terminal.Kind != ExecutionTerminalOutcomeKind.Completed)
                throw new InvalidDataException($"{order} {result.Disposition} {string.Join(", ", result.Diagnostics)}");
            var operations = checkpoint.DurableOperations;
            if (operations.Length != 3 || operations.Any(op => op.Status != DurableOperationStatus.Dispositioned ||
                    op.Admission?.Disposition != DurableOperationAdmissionDisposition.Accepted)
                || checkpoint.Inbox.Length != 3 || checkpoint.Inbox.Any(r => r.Receipt is null))
                throw new InvalidDataException("Missing durable operation or reply");
            if (checkpoint.Activations.Length != 4 ||
                checkpoint.Activations[^1].Evidence.Trace[^1].Kind != ProcessTraceEventKind.TerminalReached ||
                checkpoint.Activations.Any(a => a.Evidence.Definition != model.Plan.DefinitionReference))
                throw new InvalidDataException("Missing or unbound activation evidence");
            var payment = operations.Single(op => op.Request.Contract.Definition.DefinitionId.Value == "authorize");
            var http = remote.HttpTicks - before;
            if (replay)
            {
                var recovered = await Bind(store).RunRequestsAsync(context, model.Plan, start);
                if (recovered.Snapshot?.Checkpoint.Continuation.Terminal.Kind != ExecutionTerminalOutcomeKind.Completed ||
                    remote.HttpTicks != before + http)
                    throw new InvalidDataException("Terminal replay repeated an effect");
            }
            return new { order, calls, activations = checkpoint.Activations.Length, replies = checkpoint.Inbox.Length,
                resumes, elapsed, http, allocated, attempts = payment.Attempts.Length,
                reconciliations = payment.Reconciliations.Length, replay };
        }

        if (mode != "measure")
        {
            var store = new MeasuredStore(postgres);
            var row = await Place(store, Bind(store), "restart", true);
            Console.WriteLine(JsonSerializer.Serialize(row));
            return;
        }
        var memory = new InMemoryProcessDurableStore();
        string[] scenarios = ["clean", "retry", "lost"];
        List<object> batches = [];
        for (int round = -1; round < 3; ++round)
        for (int step = 0; step < 3; ++step)
        {
            string scenario = scenarios[(trial + round + step + 3) % 3];
            for (int position = 0; position < 2; ++position)
            {
                bool persist = (trial + round + step + position) % 2 == 0;
                string arm = persist ? "postgres" : "memory";
                var store = new MeasuredStore(persist ? postgres : memory);
                var runtime = Bind(store);
                List<object> rows = [];
                for (int i = 0; i < (round < 0 ? 3 : count); ++i)
                    rows.Add(await Place(store, runtime, $"{scenario}-{arm}-{round}-{i}", round < 0));
                batches.Add(new { round, scenario, arm, rows });
            }
        }
        Console.WriteLine(JsonSerializer.Serialize(batches));
    }
}
