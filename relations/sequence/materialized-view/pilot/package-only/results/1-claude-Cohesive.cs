using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private readonly PostgresRootedView<Load, Document> _view;

    private static RootedRelation<Document> Describe()
    {
        var root = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = root.Children<Stop>(s => s.LoadId);
        return root.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, root.Root, l => l.Reference)
            .Collection(d => d.Stops, stops, s => s.Id, item => item.Id, child =>
            {
                child.Field(item => item.Sequence, stops, s => s.Sequence);
                child.OrderBy(item => item.Sequence); // ties: ordinal child ID
            })
            .BuildRelation(new("LoadSearch"));
    }

    private static readonly RootedRelation<Document> Plan = Describe();

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        _view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 100), "public")
            .Table<Stop>("stops", s => s.LoadId)
            .Open(name, Plan, d => d.Id, operators);
    }

    public Task InitializeAsync() => _view.InitializeAsync();
    public Task BackfillAsync() => _view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => _view.GetAsync(id);
}
