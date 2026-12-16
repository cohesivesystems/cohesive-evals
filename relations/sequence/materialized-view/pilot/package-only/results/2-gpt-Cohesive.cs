using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;
    static readonly RootedRelation<Document> Plan = Build();
    readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        // Each load contributes one child lookup; each stop can add one facility dependency.
        var limits = new RootedPageLimits(
            Roots: size,
            SourceRows: SourceRowLimit,
            Dependencies: (int)Math.Min((long)size + SourceRowLimit, int.MaxValue),
            ExecutionRows: (int)Math.Min((long)size + 2 * SourceRowLimit, int.MaxValue));

        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id, limits)
            .Table<Stop>("stops", s => s.LoadId)
            .Bind<Facility>((ids, take, cancellationToken) =>
                ReadFacilitiesAsync(facilities, ids, take, cancellationToken))
            .Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence);
                child.Field(i => i.FacilityName, facilities, f => f.Name);
                child.OrderBy(i => i.Sequence);
            })
            .BuildRelation(new("LoadSearch"));
    }

    static async Task<Facility[]> ReadFacilitiesAsync(IMongoCollection<Facility> facilities,
        IReadOnlyList<string> ids, int take, CancellationToken cancellationToken)
    {
        if (ids.Count == 0)
            return [];

        var filter = Builders<Facility>.Filter.In("_id", ids);
        var matches = await facilities.Find(filter).Limit(take).ToListAsync(cancellationToken);
        return matches.ToArray();
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
}
