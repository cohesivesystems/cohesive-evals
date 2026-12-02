using Fulfillment.Application;
using Npgsql;

internal static class Publisher
{
    public static Func<string, PageStore, CancellationToken, Task> ForLocation(NpgsqlDataSource source)
    {
        var reader = PickList.Prepare(source);
        return async (key, store, ct) => await store.Replace(key, await reader.ReadAsync(key, ct), ct);
    }

    public static Task Build(NpgsqlDataSource source, PageStore target) =>
        PickListPublication.Prepare(source, target.Replace).RebuildAsync();
}
