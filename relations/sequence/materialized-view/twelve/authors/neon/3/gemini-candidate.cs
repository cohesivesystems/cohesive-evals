using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private const int SourceRowLimit = 100;
    private static readonly RootedRelation<Document> Plan = Build();
    private readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size,
        NpgsqlDataSource operators)
    {
        // Each root can reach six scalar lookups and four child sources.
        // Each stop can also contribute a facility dependency.
        int dependencyLimit = (int)Math.Min(int.MaxValue, 10L * size + SourceRowLimit);
        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: SourceRowLimit, Dependencies: dependencyLimit))
            .Table<Stop>("stops", s => s.LoadId)
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Table<DispatchNote>("dispatch_notes", n => n.LoadId)
            .Table<Carrier>("carriers", c => c.Id)
            .Table<Customer>("customers", c => c.Id)
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
            .Bind(MongoReader<Facility>(db, "facilities"))
            .Bind(MongoReader<Preferences>(db, "preferences"))
            .Bind(MongoReader<Profile>(db, "profiles"))
            .GroupDependenciesByRoot()
            .Open(name, Plan, d => d.Id, operators);
    }

    private static Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> MongoReader<T>(
        IMongoDatabase db, string name)
    {
        var collection = db.GetCollection<T>(name);
        return async (ids, take, ct) =>
        {
            var filter = Builders<T>.Filter.In("_id", ids);
            var rows = await collection.Find(filter).Limit(take).ToListAsync(ct);
            return rows.ToArray();
        };
    }

    private static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<DispatchNote>(n => n.LoadId);

        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var carriers = loads.Optional<Carrier>(l => l.CarrierId);
        var customers = loads.Optional<Customer>(l => l.CustomerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var preferences = loads.Optional<Customer, Preferences>(customers, c => c.Id);
        var profiles = loads.Optional<Carrier, Profile>(carriers, c => c.Id);

        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carriers, c => c.Name)
            .Field(d => d.CustomerName, customers, c => c.Name)
            .Field(d => d.EquipmentType, types, t => t.Name)
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profiles, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence);
                child.Field(i => i.FacilityName, facilities, f => f.Name);
            })
            .Collection(d => d.Shipments, shipments, s => s.Id, i => i.Id,
                child => child.Field(i => i.Name, shipments, s => s.Name))
            .Collection(d => d.Events, events, e => e.Id, i => i.Id,
                child => child.Field(i => i.Name, events, e => e.Name))
            .Collection(d => d.Notes, notes, n => n.Id, i => i.Id,
                child => child.Field(i => i.Name, notes, n => n.Name))
            .BuildRelation(new("LoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (before is TrackingEvent prior && after is TrackingEvent next && prior.LoadId != next.LoadId)
        {
            await ApplyAsync<T>(before, null);
            await ApplyAsync<T>(null, after);
            return;
        }
        await view.ApplyAsync(before, after);
    }
}
