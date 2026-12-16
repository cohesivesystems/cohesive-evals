using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

#if ALIASES
public sealed class Search : Materialized<Document>, ISearch
#else
public sealed class Search : ISearch
#endif
{
    static readonly RootedRelation<Document> Plan = Build();
#if !ALIASES
    readonly PostgresRootedView<Load, Document> view;
#endif

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
#if ALIASES
        : base(sql, db, size)
    {
        var tables = Tables()
#else
    {
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 16 * Math.Max(size, 100), ConcurrentReads: 4))
            .Table<Customer>("customers", c => c.Id)
            .Table<Stop>("stops", s => s.LoadId)
            .Bind(Mongo<Facility>("facilities"))
            .GroupDependenciesByRoot().UseSourceLookups()
#endif
            .Table<Carrier>("carriers", c => c.Id)
#if MANAGERS
            .Table<AccountManager>("account_managers", m => m.Id)
#endif
            .Table<Equipment>("equipment")
            .Table<EquipmentType>("equipment_types")
#if ASSIGNMENTS
            .Table<EquipmentAssignment>("equipment_assignments")
#endif
            .Table<Shipment>("shipments")
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Table<DispatchNote>("dispatch_notes")
            .Bind(Mongo<Preferences>("preferences"))
            .Bind(Mongo<Profile>("profiles"));
        view = tables.Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
#if MANAGERS
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
#endif
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
#if ASSIGNMENTS
        var extra = loads.Children<EquipmentAssignment>(a => a.LoadId);
        var unit = loads.Optional<EquipmentAssignment, Equipment>(extra, a => a.EquipmentId);
        var assignedType = loads.Optional<Equipment, EquipmentType>(unit, e => e.TypeId);
#endif
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
#if ALIASES
        var (stops, sites, aliases) = Visits(loads, customer);
#else
        var stops = loads.Children<Stop>(s => s.LoadId);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
#endif
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
#if SHIPMENT_NOTES
        var notes = loads.Children<Shipment, DispatchNote>(shipments, n => n.ShipmentId);
#else
        var notes = loads.Children<DispatchNote>(n => n.LoadId);
#endif
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carrier, c => c.Name)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Field(d => d.CustomerReference, customer, c => c.ExternalReference)
#if MANAGERS
            .Field(d => d.AccountManagerName, manager, m => m.Name)
#endif
            .Field(d => d.EquipmentType, types, t => t.Name)
#if ASSIGNMENTS
            .Collection(d => d.AdditionalEquipment, extra, e => e.Id, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, extra, e => e.EquipmentId);
                child.Field(i => i.TypeName, assignedType, t => t.Name);
            })
#endif
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profile, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
#if ALIASES
                child.Field(i => i.FacilityName, aliases, sites, (a, f) => a.Name ?? f.Name);
#else
                child.Field(i => i.FacilityName, facilities, f => f.Name);
#endif
            })
            .Collection(d => d.Shipments, shipments, s => s.Id, i => i.Id,
                child => child.Field(i => i.Name, shipments, s => s.Name))
            .Collection(d => d.Events, events, e => e.Id, i => i.Id,
                child => child.Field(i => i.Name, events, e => e.Name))
            .Collection(d => d.Notes, notes, n => n.Id, i => i.Id,
                child => child.Field(i => i.Name, notes, n => n.Name))
            .BuildRelation(new("WideLoadSearch"));
    }
#if !ALIASES

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await view.ApplyAsync(before, after);
    }
#endif
}

#if ROUTES
public sealed class RouteSearch : Materialized<RouteDocument>
{
    static readonly RootedRelation<RouteDocument> Plan = Build();

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, size) => view = Tables().Open(name, Plan, d => d.Id, operators);

    static RootedRelation<RouteDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var (stops, sites, aliases) = Visits(loads, customer);
        return loads.Project<RouteDocument>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, aliases, sites, (a, f) => a.Name ?? f.Name);
            })
            .BuildRelation(new("RouteSearch"));
    }
}
#endif

#if ALIASES
public abstract class Materialized<TDocument>(NpgsqlConnection sql, IMongoDatabase db, int size) where TDocument : class
{
    protected PostgresRootedView<Load, TDocument> view = null!;
    protected Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
        => async (ids, take, ct) => (await db.GetCollection<T>(collection)
            .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

    protected PostgresRootedTables<Load> Tables() =>
        PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 32 * Math.Max(size, 100), ConcurrentReads: 4))
            .GroupDependenciesByRoot().UseSourceLookups()
            .Input<Customer>("customers")
            .Input<Stop>("stops")
            .Input<Facility>("facilities", Mongo<Facility>("facilities"))
            .Input<FacilityAlias>("facility_aliases");

    protected static (RootedChildren<Load, Stop>, RelationQueryExpressionBoundNode<Facility>,
        RelationQueryExpressionBoundNode<FacilityAlias>) Visits(
        RootedBranch<Load> loads, RelationQueryExpressionBoundNode<Customer> customer)
    {
#if ACTIVE
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
#else
        var stops = loads.Children<Stop>(s => s.LoadId);
#endif
        var sites = stops.Optional<Facility>(s => s.FacilityId);
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(sites, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);
        return (stops, sites, aliases);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task<TDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task BackfillAsync() => view.BackfillAsync();

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
#if ROUTES
        if (!view.HandlesChange<T>()) return Task.CompletedTask;
#endif
        return view.ApplyAsync(before, after);
    }
}
#endif
