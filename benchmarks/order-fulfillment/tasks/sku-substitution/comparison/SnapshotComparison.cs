// Test fixture only. Keep string array receivers on the heap until both snapshot
// expressions have completed. The span comparison starts inside this method.
internal static class SnapshotComparison
{
    public static bool SequenceEqual(this string[]? before, string[]? after, IEqualityComparer<string>? comparer = null) =>
        before.AsSpan().SequenceEqual(after, comparer);
}
