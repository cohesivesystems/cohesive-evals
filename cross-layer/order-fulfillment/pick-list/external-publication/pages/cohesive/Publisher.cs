using Npgsql;

internal static class Publisher
{
    public static Task Build(NpgsqlDataSource source, PageStore target) =>
        PickListPublication.Prepare(source, target.Replace).RebuildAsync();
}
