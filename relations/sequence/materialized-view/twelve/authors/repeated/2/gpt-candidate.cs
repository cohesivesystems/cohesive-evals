using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    static readonly RootedRelation<Document> Plan = Build();
    readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        const int sourceRows = 100;
        // Budget per-root traversal keys plus keys contributed by the bounded child rows.
        var dependencies = (int)Math.Min(int.MaxValue, 11L * size + 5 * sourceRows);
        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: sourceRows, Dependencies: dependencies))
            .Table<Stop>("stops", s => s.LoadId)
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Table<DispatchNote>("dispatch_notes", n => n.LoadId)
            .Table<Carrier>("carriers", c => c.Id)
            .Table<Customer>("customers", c => c.Id)
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
            .Bind<Facility>(MongoReader<Facility>(db, "facilities"))
            .Bind<Preferences>(MongoReader<Preferences>(db, "preferences"))
            .Bind<Profile>(MongoReader<Profile>(db, "profiles"))
            .GroupDependenciesByRoot().Open(name, Plan, d => d.Id, operators);
    }

    static Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> MongoReader<T>(
        IMongoDatabase db, string collectionName)
    {
        var collection = db.GetCollection<T>(collectionName);
        return async (ids, take, ct) =>
            (await collection.Find(Builders<T>.Filter.In("_id", ids))
                .Limit(take).ToListAsync(ct)).ToArray();
    }

    static RootedRelation<Document> Build()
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
        var equipmentTypes = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var preferences = loads.Optional<Customer, Preferences>(customers, c => c.Id);
        var profiles = loads.Optional<Carrier, Profile>(carriers, c => c.Id);

        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carriers, c => c.Name)
            .Field(d => d.CustomerName, customers, c => c.Name)
            .Field(d => d.EquipmentType, equipmentTypes, t => t.Name)
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profiles, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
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
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
