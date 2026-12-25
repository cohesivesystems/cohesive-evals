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
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Read<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        view = PostgresRootedView.ForIndexedSources<Load>(sql, "loads", roots: size)
            .Input<Carrier>("carriers")
            .Input<Customer>("customers")
            .Input<AccountManager>("account_managers")
            .Input<FacilityAlias>("facility_aliases")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<EquipmentAssignment>("equipment_assignments")
            .Input<Stop>("stops")
            .Input<Shipment>("shipments")
            .Input<TrackingEvent>("tracking_events")
            .Input<DispatchNote>("dispatch_notes")
            .Input<Facility>("facilities", Read<Facility>("facilities"))
            .Input<Preferences>("preferences", Read<Preferences>("preferences"))
            .Input<Profile>("profiles", Read<Profile>("profiles"))
            .Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var assignments = loads.Children<EquipmentAssignment>(a => a.LoadId);
        var assignedEquipment = assignments.Optional<Equipment>(a => a.EquipmentId);
        var assignedTypes = assignedEquipment.Optional<EquipmentType>(e => e.TypeId);
        var additionalEquipment = assignments.ProjectMany(a =>
            new AssignedUnit(a.Id, a.EquipmentId, assignedTypes.Row.Name));
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(facilities, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);
        var visits = stops.ProjectMany(s => new Visit(s.Id, s.Sequence,
            aliases.Row.Name ?? facilities.Row.Name)).OrderBy(v => v.Sequence);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = shipments.Children<DispatchNote>(n => n.ShipmentId);
        return loads.Project(l => new Document(l.Id, l.Reference, carrier.Row.Name,
            customer.Row.Name, types.Row.Name, preferences.Row.Name, profile.Row.Name,
            visits.Items, shipments.Select(s => new Item(s.Id, s.Name)),
            events.Select(e => new Item(e.Id, e.Name)), notes.Select(n => new Item(n.Id, n.Name)),
            customer.Row.ExternalReference, manager.Row.Name, additionalEquipment.Items))
            .BuildRelation(new("WideLoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

public sealed class RouteSearch
{
    static readonly RootedRelation<RouteDocument> Plan = Build();
    readonly Cohesive.Relations.Execution.IMaterializedView<RouteDocument> view;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        async Task<Facility[]> ReadFacilities(IReadOnlyList<string> ids, int take, CancellationToken ct)
            => (await db.GetCollection<Facility>("facilities")
                .Find(Builders<Facility>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        view = PostgresRootedView.ForIndexedSources<Load>(sql, "loads", roots: size)
            .Input<Customer>("customers")
            .Input<Stop>("stops")
            .Input<Facility>("facilities", ReadFacilities)
            .Input<FacilityAlias>("facility_aliases")
            .Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<RouteDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(facilities, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);
        var visits = stops.ProjectMany(s => new Visit(s.Id, s.Sequence,
            aliases.Row.Name ?? facilities.Row.Name)).OrderBy(v => v.Sequence);

        return loads.Project(l => new RouteDocument(l.Id, l.Reference, customer.Row.Name, visits.Items))
            .BuildRelation(new("RouteSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
