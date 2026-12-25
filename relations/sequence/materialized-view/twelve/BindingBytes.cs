/// <summary>Thread-local allocation deltas for synchronous regions in one sequential page worker.</summary>
public static class BindingBytes
{
    static readonly Dictionary<string, (long Bytes, int Calls)> totals = new();

    public static void Reset() => totals.Clear();

    public static object Snapshot() => totals.ToDictionary(p => p.Key,
        p => new { bytes = p.Value.Bytes, calls = p.Value.Calls });

    public readonly struct Scope(string name) : IDisposable
    {
        readonly int thread = Environment.CurrentManagedThreadId;
        readonly long start = GC.GetAllocatedBytesForCurrentThread();

        public void Dispose()
        {
            var bytes = GC.GetAllocatedBytesForCurrentThread() - start;
            if (thread != Environment.CurrentManagedThreadId || bytes < 0)
                throw new InvalidOperationException("Allocation scope crossed a thread boundary.");
            var previous = totals.GetValueOrDefault(name);
            totals[name] = (previous.Bytes + bytes, previous.Calls + 1);
        }
    }
}
