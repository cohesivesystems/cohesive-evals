using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private const int MaximumStopRows = 100;
    private static readonly RootedRelation<Document> Relation = DescribeRelation();

    private readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        // The traversal records one dependency per load, with one result row per stop or stopless load.
        var limits = new RootedPageLimits(Roots: size, SourceRows: MaximumStopRows, Dependencies: size,
            ExecutionRows: (int)Math.Min((long)size + MaximumStopRows, int.MaxValue));

        view = PostgresRootedView.For<Load>(sql, "loads", load => load.Id, limits)
            .Table<Stop>("stops", stop => stop.LoadId)
            .Open(name, Relation, document => document.Id, operators);
    }

    public Task InitializeAsync() => view.InitializeAsync();

    public Task BackfillAsync() => view.BackfillAsync();

    public Task<Document?> GetAsync(string id) => view.GetAsync(id);

    private static RootedRelation<Document> DescribeRelation()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(load => load.Id);
        var stops = loads.Children<Stop>(stop => stop.LoadId);

        return loads.Project<Document>()
            .Identity(document => document.Id)
            .Field(document => document.Reference, loads.Root, load => load.Reference)
            .Collection(document => document.Stops, stops, stop => stop.Id, item => item.Id, child =>
            {
                child.Field(item => item.Sequence, stops, stop => stop.Sequence);
                child.OrderBy(item => item.Sequence);
            })
            .BuildRelation(new("LoadSearch"));
    }
}
