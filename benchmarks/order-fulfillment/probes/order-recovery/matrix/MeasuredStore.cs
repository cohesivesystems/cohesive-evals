using System.Diagnostics;
using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using Cohesive.Storage.Processes;

// One order at a time. Sum inclusive provider calls separately from HTTP.
// Fail on overlap instead of charging a worker lease renewal twice.
sealed class MeasuredStore(IProcessDurableStore inner) : IProcessDurableStore
{
    public ProcessDurableStoreCapabilities Capabilities => inner.Capabilities;
    readonly List<object> calls = [];
    int active;

    public object[] TakeCalls()
    {
        var result = calls.ToArray();
        calls.Clear();
        return result;
    }

    async Task<T> Measure<T>(string kind, Func<Task<T>> action)
    {
        if (Interlocked.Exchange(ref active, 1) != 0)
            throw new InvalidDataException("Overlapping store calls");
        try
        {
            long bytes = GC.GetTotalAllocatedBytes(true);
            long start = Stopwatch.GetTimestamp();
            var result = await action();
            long elapsed = Stopwatch.GetTimestamp() - start;
            long allocated = GC.GetTotalAllocatedBytes(true) - bytes;
            calls.Add(new { kind, elapsed, allocated });
            return result;
        }
        finally
        {
            Volatile.Write(ref active, 0);
        }
    }

    public Task<ProcessDurableStoreSnapshot?> LoadAsync(OperationContext context, ProcessInstanceId id) =>
        Measure("load", () => inner.LoadAsync(context, id));

    public Task<ProcessStoreMutationResult> InitializeAsync(OperationContext context, ProcessCommitId id,
        ProcessDurableCheckpoint checkpoint) => Measure("initialize", () => inner.InitializeAsync(context, id, checkpoint));

    public Task<ProcessStoreMutationResult> AdmitInputAsync(OperationContext context, ProcessInstanceId id,
        ProcessActivationInput input, DateTimeOffset at) => Measure("input", () => inner.AdmitInputAsync(context, id, input, at));

    public Task<ProcessStoreMutationResult> AcquireWorkerAsync(OperationContext context, ProcessInstanceId id,
        ProcessStorageRevision revision, string owner, TimeSpan lease, DateTimeOffset at) =>
        Measure("acquire", () => inner.AcquireWorkerAsync(context, id, revision, owner, lease, at));

    public Task<ProcessStoreMutationResult> RenewWorkerAsync(OperationContext context, ProcessInstanceId id,
        string owner, ProcessWorkerFence fence, TimeSpan lease, DateTimeOffset at) =>
        Measure("renew", () => inner.RenewWorkerAsync(context, id, owner, fence, lease, at));

    public Task<ProcessStoreMutationResult> CommitAsync(OperationContext context, ProcessDurableCommit commit) =>
        Measure("commit", () => inner.CommitAsync(context, commit));
}
