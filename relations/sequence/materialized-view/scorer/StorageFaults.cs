#if COHESIVE
using Cohesive.Adapters.Postgres.Testing;
#endif

enum StorageFault { None, TruncateOwners, AdvanceCursor }

sealed partial class Suite
{
    public StorageFault Injection { get; init; }

#if COHESIVE
    async Task TruncateOwners(string key, string[] owners)
    {
        var removed = await new RootedViewTestFaults(db).TruncateOwnersAsync(name, key, size);
        // Injection errors are fixture failures. Never give mutation credit for them.
        if (!removed.Order(StringComparer.Ordinal).SequenceEqual(owners.Order(StringComparer.Ordinal).Skip(size)))
            throw new InvalidOperationException("The storage hook removed unexpected owners.");
    }

    Task AdvanceCursor()
    {
        var keys = data.Loads.Keys.Order(StringComparer.Ordinal).Take(2 * size).ToArray();
        return new RootedViewTestFaults(db).AdvanceCursorAsync(name, keys[size - 1], keys[^1]);
    }
#endif
}
