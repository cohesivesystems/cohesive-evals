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
        var facilities = db.GetCollection<Facility>("facilities");
        var preferences = db.GetCollection<Preferences>("preferences");
        var profiles = db.GetCollection<Profile>("profiles");
        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 300))
            .Table<Stop>("stops", s => s.LoadId)
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", s => s.LoadId)
            .Table<DispatchNote>("dispatch_notes", s => s.LoadId)
            .Bind<Facility>(async (ids, take, ct) =>
                (await facilities.Find(f => ids.Contains(f.Id)).Limit(take).ToListAsync(ct)).ToArray())
            .Bind<Preferences>(async (ids, take, ct) =>
                (await preferences.Find(f => ids.Contains(f.Id)).Limit(take).ToListAsync(ct)).ToArray())
            .Bind<Profile>(async (ids, take, ct) =>
                (await profiles.Find(f => ids.Contains(f.Id)).Limit(take).ToListAsync(ct)).ToArray())
            .Table<Carrier>("carriers", c => c.Id)
            .Table<Customer>("customers", c => c.Id)
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
            .GroupDependenciesByRoot().Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(s => s.LoadId);
        var notes = loads.Children<DispatchNote>(s => s.LoadId);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var carriers = loads.Optional<Carrier>(l => l.CarrierId);
        var customers = loads.Optional<Customer>(l => l.CustomerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var prefs = loads.Optional<Customer, Preferences>(customers, c => c.Id);
        var profs = loads.Optional<Carrier, Profile>(carriers, c => c.Id);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carriers, c => c.Name)
            .Field(d => d.CustomerName, customers, c => c.Name)
            .Field(d => d.EquipmentType, types, t => t.Name)
            .Field(d => d.Preferences, prefs, p => p.Name)
            .Field(d => d.Profile, profs, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, facilities, f => f.Name);
            })
            .Collection(d => d.Shipments, shipments, s => s.Id, i => i.Id,
                c => c.Field(i => i.Name, shipments, s => s.Name))
            .Collection(d => d.Events, events, s => s.Id, i => i.Id,
                c => c.Field(i => i.Name, events, s => s.Name))
            .Collection(d => d.Notes, notes, s => s.Id, i => i.Id,
                c => c.Field(i => i.Name, notes, s => s.Name))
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
        await view.ApplyAsync(after is null ? before : null, after);
    }
}
