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
#if FACILITIES
            .Bind<Facility>(async (ids, take, ct) =>
                (await facilities.Find(f => ids.Contains(f.Id)).Limit(take).ToListAsync(ct)).ToArray())
#endif
#if CARRIERS
            .Table<Carrier>("carriers", c => c.Id)
#endif
            .Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
#if FACILITIES
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
#endif
#if CARRIERS
        var carriers = loads.Optional<Carrier>(l => l.CarrierId);
#endif
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
#if CARRIERS
            .Field(d => d.CarrierName, carriers, c => c.Name)
#endif
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence);
#if FACILITIES
                child.Field(i => i.FacilityName, facilities, f => f.Name);
#endif
            })
            .BuildRelation(new("LoadSearch"))
            .OrderPageChildrenBy(nameof(Item.Sequence));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
#if CHANGES
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
#endif
}
