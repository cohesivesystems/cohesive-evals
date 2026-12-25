using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;

public static class LoadSearch
{
    static readonly RootedRelation<Document> Plan = Build();

    public static IMaterializedView<Document> Open(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<Carrier>("carriers")
            .Input<AccountManager>("account_managers")
            .Input<EquipmentAssignment>("equipment_assignments")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<Shipment>("shipments")
            .Input<TrackingEvent>("tracking_events")
            .Input<DispatchNote>("dispatch_notes")
            .Input<Preferences>("preferences", db.Lookup)
            .Input<Profile>("profiles", db.Lookup)
            .Open(name, Plan, d => d.Id, operators);

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = customer.Optional<AccountManager>(c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = equipment.Optional<EquipmentType>(e => e.TypeId);
        var assignments = loads.Children<EquipmentAssignment>(a => a.LoadId);
        var assignedEquipment = assignments.Optional<Equipment>(a => a.EquipmentId);
        var assignedTypes = assignedEquipment.Optional<EquipmentType>(e => e.TypeId);
        var additionalEquipment = assignments.ProjectMany(a => new AssignedUnit(
            a.Id, a.EquipmentId, assignedTypes.Row.Name));
        var preferences = customer.Optional<Preferences>(c => c.Id);
        var profile = carrier.Optional<Profile>(c => c.Id);
        var visits = Visits(loads, customer);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = shipments.Children<DispatchNote>(n => n.ShipmentId);

        return loads.Project(l => new Document(
            Id: l.Id,
            Reference: l.Reference,
            CarrierName: carrier.Row.Name,
            CustomerName: customer.Row.Name,
            EquipmentType: types.Row.Name,
            Preferences: preferences.Row.Name,
            Profile: profile.Row.Name,
            Stops: visits.Items,
            Shipments: shipments.Select(s => new Item(s.Id, s.Name)),
            Events: events.Select(e => new Item(e.Id, e.Name)),
            Notes: notes.Select(n => new Item(n.Id, n.Name)),
            CustomerReference: customer.Row.ExternalReference,
            AccountManagerName: manager.Row.Name,
            AdditionalEquipment: additionalEquipment.Items
        )).BuildRelation(new("WideLoadSearch"));
    }

    internal static RootedCollection<Visit> Visits(
        RootedBranch<Load> loads, RelationQueryExpressionBoundNode<Customer> customer)
    {
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
        var facilities = stops.Optional<Facility>(s => s.FacilityId);
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(facilities, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);
        return stops.ProjectMany(s => new Visit(
            s.Id, s.Sequence, aliases.Row.Name ?? facilities.Row.Name))
            .OrderBy(v => v.Sequence);
    }

    internal static PostgresRootedTables<Load> Tables(NpgsqlConnection sql, IMongoDatabase db, int size) =>
        PostgresRootedView.ForIndexedSources<Load>(sql, "loads", size)
            .Input<Customer>("customers")
            .Input<Stop>("stops")
            .Input<Facility>("facilities", db.Lookup)
            .Input<FacilityAlias>("facility_aliases");

    internal static Task ApplyAsync<TDocument, T>(IMaterializedView<TDocument> view, T? before, T? after)
        where TDocument : class
        where T : class
    {
        if (before is Stop { Cancelled: true })
            before = null;
        if (after is Stop { Cancelled: true })
            after = null;

        return before is null && after is null ? Task.CompletedTask : view.ApplyAsync(before, after);
    }
}

// The fixed evaluation contract constructs these types and returns Task without counts.
public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators) : ISearch
{
    readonly IMaterializedView<Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        LoadSearch.ApplyAsync(view, before, after);
}

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
{
    static readonly RootedRelation<RouteDocument> Plan = Build();

    readonly IMaterializedView<RouteDocument> view =
        LoadSearch.Tables(sql, db, size).Open(name, Plan, d => d.Id, operators);

    static RootedRelation<RouteDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var visits = LoadSearch.Visits(loads, customer);
        return loads.Project(l => new RouteDocument(l.Id, l.Reference, customer.Row.Name, visits.Items))
            .BuildRelation(new("RouteSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        LoadSearch.ApplyAsync(view, before, after);
}
