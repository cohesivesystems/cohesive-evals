using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using Cohesive.Storage.Processes;
using Npgsql;

static class Worker
{
    public static async Task Run(string host, string endpoint, string order, string role, long accepted)
    {
        var context = OperationContext.Create();
        var model = new Shipping();
        var start = model.Start(order, new DateTimeOffset(accepted, TimeSpan.Zero));
        using var client = new HttpClient { BaseAddress = new Uri(endpoint) };
        var remote = new Remote(model.Plan, client, crash: false);
        string connection = CommitFault.Connection(host);
        await using var db = NpgsqlDataSource.Create(connection);
        await using var control = await db.OpenConnectionAsync();
        await using var target = NpgsqlDataSource.Create(connection +
            ";Pooling=false;Application Name=shipping-cut;Options=-c synchronous_commit=on");
        await using var admin = new NpgsqlConnection(connection + ";Database=postgres");
        if (role == "start") await admin.OpenAsync();
        var fault = role == "start" ? new CommitFault(order, admin, control, target) : null;
        var store = new MeasuredStore(CommitFault.Store(db), fault);
        var runtime = new ProcessDurableRuntime(store, model,
            new($"worker-{Environment.ProcessId}", TimeSpan.FromSeconds(3), maxAmbiguousStoreMutationAttempts: 3),
            model.Bindings, storeMutationExceptionClassifier: PostgresProcessStoreMutationExceptionClassifier.Instance,
            operationAdapterResolver: new DurableOperationAdapterCatalog([remote]));
        try
        {
            var result = await runtime.RunRequestsAsync(context, model.Plan, start);
            var steps = new List<string> { result.Disposition.ToString() };
            if (role == "resume" && result.Disposition == ProcessDurableRuntimeDisposition.Unsupported &&
                result.Snapshot?.Checkpoint.DurableOperations.Any(op =>
                    op.Status == DurableOperationStatus.ReconciliationRequired) == true)
            {
                result = await runtime.RunRequestsAsync(context, model.Plan, start);
                steps.Add(result.Disposition.ToString());
            }
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                steps, failure = fault?.Evidence, revision = result.Snapshot?.Revision.Ordinal
            }));
        }
        finally
        {
            if (fault != null) await fault.Reopen();
        }
    }
}
