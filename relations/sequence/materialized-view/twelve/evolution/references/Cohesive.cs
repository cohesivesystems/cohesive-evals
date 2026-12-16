using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;

public static class LoadSearch
{
    public static RootedRelation<Document> Plan { get; } = Build();

    public static IMaterializedView<Document> Open(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<Carrier>("carriers")
#if MANAGERS
            .Input<AccountManager>("account_managers")
#endif
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
#if ASSIGNMENTS
            .Input<EquipmentAssignment>("equipment_assignments")
#endif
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
#if MANAGERS
        var manager = customer.Optional<AccountManager>(c => c.ManagerId);
#endif
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = equipment.Optional<EquipmentType>(e => e.TypeId);
#if ASSIGNMENTS
        var extra = loads.Children<EquipmentAssignment>(a => a.LoadId);
        var unit = extra.Optional<Equipment>(a => a.EquipmentId);
        var assignedType = unit.Optional<EquipmentType>(e => e.TypeId);
#endif
        var preferences = customer.Optional<Preferences>(c => c.Id);
        var profile = carrier.Optional<Profile>(c => c.Id);
        var visits = Visits(loads, customer);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
#if SHIPMENT_NOTES
        var notes = shipments.Children<DispatchNote>(n => n.ShipmentId);
#else
        var notes = loads.Children<DispatchNote>(n => n.LoadId);
#endif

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
#if REFERENCE
            Notes: notes.Select(n => new Item(n.Id, n.Name)),
            CustomerReference: customer.Row.ExternalReference
#else
            Notes: notes.Select(n => new Item(n.Id, n.Name))
#endif
#if MANAGERS
            , AccountManagerName: manager.Row.Name
#endif
#if ASSIGNMENTS
            , AdditionalEquipment: extra.Select(a =>
                new AssignedUnit(a.Id, a.EquipmentId, assignedType.Row.Name))
#endif
        )).BuildRelation(new("WideLoadSearch"));
    }

#if ROUTES
    public static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoutes();

    public static IMaterializedView<RouteDocument> OpenRoutes(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size).Open(name, RoutePlan, d => d.Id, operators);

    static RootedRelation<RouteDocument> BuildRoutes()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var visits = Visits(loads, customer);
        return loads.Project(l => new RouteDocument(l.Id, l.Reference, customer.Row.Name, visits.Items))
            .BuildRelation(new("RouteSearch"));
    }
#endif

    static PostgresRootedTables<Load> Tables(NpgsqlConnection sql, IMongoDatabase db, int size) =>
        PostgresRootedView.ForIndexedSources<Load>(sql, "loads", size)
            .Input<Customer>("customers")
            .Input<Stop>("stops")
#if ALIASES
            .Input<FacilityAlias>("facility_aliases")
#endif
            .Input<Facility>("facilities", db.Lookup);

    static RootedCollection<Visit> Visits(
        RootedBranch<Load> loads, RootedBinding<Load, Customer> customer)
    {
#if ACTIVE
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
#else
        var stops = loads.Children<Stop>(s => s.LoadId);
#endif
        var sites = stops.Optional<Facility>(s => s.FacilityId);
#if ALIASES
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(sites, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);
        return stops.ProjectMany(s => new Visit(s.Id, s.Sequence, aliases.Row.Name ?? sites.Row.Name))
#else
        return stops.ProjectMany(s => new Visit(s.Id, s.Sequence, sites.Row.Name))
#endif
            .OrderBy(v => v.Sequence);
    }
}
