using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using Cohesive.Storage.Processes;
using Npgsql;

// Stop immediately after a successful local store mutation. The driver
// independently reads both copies before asking the supervisor to kill the primary.
sealed class CommitFault(string order, NpgsqlConnection control)
{
    public static string Connection(string host) =>
        $"Host={host};Database=shipping_cut;Username=postgres;Password=fixture-only";
    public static PostgresProcessDurableStore Store(NpgsqlDataSource source) =>
        new(source, new("orders", schema: "public", table: "shipping"));

    public static async Task Prepare(string host)
    {
        await using var admin = new NpgsqlConnection(Connection(host) + ";Database=postgres");
        await admin.OpenAsync();
        await new NpgsqlCommand("CREATE DATABASE shipping_cut", admin).ExecuteNonQueryAsync();
        await using var db = NpgsqlDataSource.Create(Connection(host));
        await Store(db).EnsureCreatedAsync(OperationContext.Create());
    }

    readonly bool admission = order.StartsWith("admit-");
    bool Match(ProcessDurableCheckpoint checkpoint) => order.StartsWith("finish-")
        ? checkpoint.Continuation.Terminal.Kind == ExecutionTerminalOutcomeKind.Completed
        : checkpoint.DurableOperations.Any(op =>
            op.Request.Contract.Definition.DefinitionId.Value == "authorize" &&
            op.Status == (admission ? DurableOperationStatus.Dispositioned : DurableOperationStatus.Acknowledged));

    public async Task<ProcessStoreMutationResult> Commit(OperationContext context, ProcessDurableCommit commit,
        IProcessDurableStore inner)
    {
        if (!Match(commit.Checkpoint)) return await inner.CommitAsync(context, commit);
        var split = await Server.Disconnect(control);
        var result = await inner.CommitAsync(context, commit);
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            split, prior = commit.ExpectedRevision.Ordinal, commit = commit.Id.Value,
            disposition = result.Disposition.ToString(), revision = result.Snapshot?.Revision.Ordinal
        }));
        // Do not allow another activation or a lease renewal on the old primary.
        Environment.Exit(79);
        return result;
    }
}
