using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.IR;
using Cohesive.Relations.Model;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    // The paged adapter has no child-order option. Normalize the stored DTO at construction.
    public sealed record Stored(string Id, string Reference, IReadOnlyList<Item> Stops
#if CARRIERS
        , string? CarrierName
#endif
    )
    {
        public IReadOnlyList<Item> Stops { get; init; } =
            Stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal).ToArray();
    }

    readonly PostgresRootedView<Load, Stored> view;
    static readonly RootedRelation<Stored> Plan = Build();

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        var sources = new RootedPageSources().Bind<Stop>(async (ids, ct) =>
        {
            await using var query = new NpgsqlCommand(
                "select id,load_id,seq,facility_id from stops where load_id=any($1) limit 101", sql);
            query.Parameters.AddWithValue(ids.ToArray());
            await using var rows = await query.ExecuteReaderAsync(ct);
            List<Stop> stops = [];
            while (await rows.ReadAsync(ct))
                stops.Add(new(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
            return stops.ToArray();
        });
#if FACILITIES
        sources.Bind<Facility>(async (ids, ct) =>
            (await facilities.Find(f => ids.Contains(f.Id)).Limit(101).ToListAsync(ct)).ToArray());
#endif
#if CARRIERS
        sources.Bind<Carrier>(async (ids, ct) =>
        {
            await using var query = new NpgsqlCommand("select id,name from carriers where id=any($1) limit 101", sql);
            query.Parameters.AddWithValue(ids.ToArray());
            await using var rows = await query.ExecuteReaderAsync(ct);
            List<Carrier> carriers = [];
            while (await rows.ReadAsync(ct))
                carriers.Add(new(rows.GetString(0), rows.GetString(1)));
            return carriers.ToArray();
        });
#endif
        view = new(sql, name, Plan, sources, "loads", "id",
            row => new Load((string)row["id"], (string)row["reference"]
#if CARRIERS
                , row["carrier_id"] as string
#endif
            ), d => d.Id, new(Roots: size, SourceRows: 100, Dependencies: 300),
            operatorDataSource: operators);
    }

    static RootedRelation<Stored> Build()
    {
        var q = RelationQuery.Expression();
        var loads = q.Source<Load>();
        var stops = q.TraverseInverse(loads.Node, loads.Binding,
            q.Relationship<Stop, Load>(s => s.LoadId, id: new("Stop.Load")),
            joinKind: JoinKind.Left, requirement: QueryInputRequirement.Optional);
#if FACILITIES
        var facilities = q.Traverse(stops, stops.Binding,
            q.Relationship<Stop, Facility>(s => s.FacilityId, id: new("Stop.Facility")),
            joinKind: JoinKind.Left, requirement: QueryInputRequirement.Optional);
#endif
#if CARRIERS
        var carriers = q.Traverse(facilities, loads.Binding,
            q.Relationship<Load, Carrier>(l => l.CarrierId, id: new("Load.Carrier")),
            joinKind: JoinKind.Left, requirement: QueryInputRequirement.Optional);
        var result = q.SingleOrDefault<Stored>().From(carriers, loads, l => l.Id)
            .Field(r => r.CarrierName, carriers, c => c.Name);
#elif FACILITIES
        var result = q.SingleOrDefault<Stored>().From(facilities, loads, l => l.Id);
#else
        var result = q.SingleOrDefault<Stored>().From(stops, loads, l => l.Id);
#endif
        return result.Identity(r => r.Id)
            .Field(r => r.Reference, loads, l => l.Reference)
            .Collection(r => r.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence);
#if FACILITIES
                child.Field(i => i.FacilityName, facilities, f => f.Name);
#endif
            }).BuildRelation(new("LoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public async Task<Document?> GetAsync(string id) =>
        await view.GetAsync(id) is { } row ? new(row.Id, row.Reference, row.Stops
#if CARRIERS
            , row.CarrierName
#endif
        ) : null;
#if CHANGES
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
#endif
}
