using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    static readonly RootedRelation<Document> Plan = Build();
    readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 300))
            .Table<Stop>("stops", s => s.LoadId)
            .Bind<Facility>((ids, limit, ct) => ReadFacilities(facilities, ids, limit, ct))
            .Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
        var facility = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, facility, f => f.Name);
            })
            .BuildRelation(new("LoadSearch"));
    }

    static async Task<Facility[]> ReadFacilities(IMongoCollection<Facility> facilities,
        IReadOnlyList<string> ids, int limit, CancellationToken ct)
    {
        var keys = ids.Distinct(StringComparer.Ordinal).ToArray();
        if (keys.Length == 0) return [];
        var rows = await facilities.Find(Builders<Facility>.Filter.In(f => f.Id, keys))
            .Limit(101).ToListAsync(ct);
        if (rows.Count > 100) throw new InvalidOperationException("source row limit");
        return rows.ToArray();
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
}
