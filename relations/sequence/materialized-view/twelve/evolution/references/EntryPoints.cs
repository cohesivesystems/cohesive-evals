// The fixed evaluation contract constructs these types and returns Task without counts.
public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators) : ISearch
{
    readonly IMaterializedView<Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
#if ROUTES

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
{
    readonly IMaterializedView<RouteDocument> routes = LoadSearch.OpenRoutes(sql, db, name, size, operators);

    public Task InitializeAsync() => routes.InitializeAsync();
    public Task BackfillAsync() => routes.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => routes.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => routes.ApplyAsync(before, after);
}
#endif
