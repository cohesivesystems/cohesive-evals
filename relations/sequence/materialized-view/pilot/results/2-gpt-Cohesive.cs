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
        // Each Load has a Stop lookup, and each Stop can add one Facility lookup.
        var dependencyLimit = (int)Math.Min((long)size + SourceRowLimit, int.MaxValue);
        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: SourceRowLimit, Dependencies: dependencyLimit))
            .Table<Stop>("stops", s => s.LoadId)
            .Bind<Facility>((ids, take, ct) => ReadFacilitiesAsync(facilities, ids, take, ct))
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
                child.Field(i => i.Sequence, stops, s => s.Sequence)
                    .Field(i => i.FacilityName, facilities, f => f.Name)
                    .OrderBy(i => i.Sequence);
            })
            .BuildRelation(new("LoadSearch"));
    }

    static async Task<Facility[]> ReadFacilitiesAsync(IMongoCollection<Facility> facilities,
        IReadOnlyList<string> ids, int take, CancellationToken ct)
    {
        if (ids.Count == 0)
            return [];

        var filter = Builders<Facility>.Filter.In("_id", ids);
        var options = new FindOptions<Facility> { Limit = take };
        using var cursor = await facilities.FindAsync(filter, options, ct);
        return (await cursor.ToListAsync(ct)).ToArray();
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
}
