using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private const int StopRowLimit = 100;
    private static readonly RootedRelation<Document> Relation = Describe();
    private readonly PostgresRootedView<Load, Document> _view;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        var limits = new RootedPageLimits(
            Roots: size,
            SourceRows: StopRowLimit,
            Dependencies: size,
            ExecutionRows: (int)Math.Min((long)size + StopRowLimit, int.MaxValue));

        _view = PostgresRootedView.For<Load>(sql, "loads", load => load.Id, limits)
            .Table<Stop>("stops", stop => stop.LoadId)
            .Open(name, Relation, document => document.Id, operators);
    }

    public Task InitializeAsync() => _view.InitializeAsync();

    public Task BackfillAsync() => _view.BackfillAsync();

    public Task<Document?> GetAsync(string id) => _view.GetAsync(id);

    private static RootedRelation<Document> Describe()
    {
        var root = RelationQuery.Expression().Rooted<Load>(load => load.Id);
        var stops = root.Children<Stop>(stop => stop.LoadId);

        return root.Project<Document>()
            .Identity(document => document.Id)
            .Field(document => document.Reference, root.Root, load => load.Reference)
            .Collection(document => document.Stops, stops, stop => stop.Id, item => item.Id, child =>
            {
                child.Field(item => item.Sequence, stops, stop => stop.Sequence);
                child.OrderBy(item => item.Sequence);
            })
            .BuildRelation(new("LoadSearch"));
    }
}
