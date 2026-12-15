using System.Diagnostics;

sealed record Metric(double ms, int queries, int finds, long allocated, long peak)
{
    public static Metric Last { get; set; } = null!;
    public static Metric Sum(IEnumerable<Metric> data) =>
        new(data.Sum(m => m.ms), data.Sum(m => m.queries), data.Sum(m => m.finds),
            data.Sum(m => m.allocated), data.Max(m => m.peak));
}

sealed class Meter(ISearch view, Func<int> calls, Func<int> finds) : ISearch
{
    public Task InitializeAsync() => view.InitializeAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task BackfillAsync() => Measure(view.BackfillAsync);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => Measure(() => view.ApplyAsync(before, after));

    async Task Measure(Func<Task> action)
    {
        var queries = calls();
        var lookups = finds();
        var allocated = GC.GetTotalAllocatedBytes(true);
        var start = Stopwatch.GetTimestamp();
        await action();
        var elapsed = Stopwatch.GetElapsedTime(start);
        var bytes = GC.GetTotalAllocatedBytes(true) - allocated;
        // The host measures native peak RSS with /usr/bin/time.
        Metric.Last = new Metric(elapsed.TotalMilliseconds, calls() - queries, finds() - lookups,
            bytes, 0);
    }
}
