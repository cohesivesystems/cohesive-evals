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

        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 1200, ConcurrentReads: 4))
            .Table<Carrier>("carriers", c => c.Id)
            .Table<Customer>("customers", c => c.Id)
            .Table<AccountManager>("account_managers", m => m.Id)
            .Table<FacilityAlias>("facility_aliases", a => a.Id)
            .Table<EquipmentAssignment>("equipment_assignments", a => a.LoadId)
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
            .Table<Stop>("stops", s => s.LoadId)
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Table<DispatchNote>("dispatch_notes", n => n.ShipmentId)
            .Bind(Read<Facility>("facilities"))
            .Bind(Read<Preferences>("preferences"))
            .Bind(Read<Profile>("profiles"))
            .GroupDependenciesByRoot().UseSourceLookups().Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = shipments.Children<DispatchNote>(n => n.ShipmentId);
        var assigns = loads.Children<EquipmentAssignment>(a => a.LoadId);
        var addEquip = loads.Optional<EquipmentAssignment, Equipment>(assigns, a => a.EquipmentId);
        var addType = loads.Optional<Equipment, EquipmentType>(addEquip, e => e.TypeId);
        var units = assigns.ProjectMany(a => new AssignedUnit(a.Id, a.EquipmentId, addType.Row.Name));
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(facilities, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);
        var visits = stops.ProjectMany(s => new Visit(s.Id, s.Sequence,
            aliases.Row.Name ?? facilities.Row.Name)).OrderBy(v => v.Sequence);
        var ships = shipments.ProjectMany(s => new Item(s.Id, s.Name));
        var evs = events.ProjectMany(e => new Item(e.Id, e.Name));
        var nts = notes.ProjectMany(n => new Item(n.Id, n.Name));
        return loads.Project(l => new Document(l.Id, l.Reference, carrier.Row.Name, customer.Row.Name,
                types.Row.Name, preferences.Row.Name, profile.Row.Name, visits.Items, ships.Items, evs.Items, nts.Items,
                customer.Row.ExternalReference, manager.Row.Name, units.Items))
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
    readonly PostgresRootedView<Load, RouteDocument> view;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Read<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 1200, ConcurrentReads: 4))
            .Table<Customer>("customers", c => c.Id)
            .Table<FacilityAlias>("facility_aliases", a => a.Id)
            .Table<Stop>("stops", s => s.LoadId)
            .Bind(Read<Facility>("facilities"))
            .GroupDependenciesByRoot().UseSourceLookups().Open(name + "_route", Plan, d => d.Id, operators);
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
    public Task ApplyAsync<T>(T? before, T? after) where T : class
        => (before ?? after) is Load or Customer or Stop or Facility or FacilityAlias
            ? view.ApplyAsync(before, after) : Task.CompletedTask;
}
