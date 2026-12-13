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
            .Table<Carrier>("carriers", c => c.Id)
            .Bind<Facility>(async (ids, take, ct) =>
                (await facilities.Find(f => ids.Contains(f.Id)).Limit(take).ToListAsync(ct)).ToArray())
            .Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var carriers = loads.Optional<Carrier>(l => l.CarrierId!);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carriers, c => c.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, facilities, f => f.Name);
            })
            .BuildRelation(new("LoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
