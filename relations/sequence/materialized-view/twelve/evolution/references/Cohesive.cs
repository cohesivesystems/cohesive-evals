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
#if ASSIGNMENTS
        var tables = Tables(AddDetails)
#else
        var tables = Tables()
#endif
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
#if !ASSIGNMENTS
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
#endif
#if !SHIPMENT_NOTES
            .Table<Shipment>("shipments", s => s.LoadId)
#endif
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
#if !SHIPMENT_NOTES
            .Table<DispatchNote>("dispatch_notes", n => n.LoadId)
#endif
            .Bind(Mongo<Preferences>("preferences"))
            .Bind(Mongo<Profile>("profiles"));
        view = tables.Open(name, Plan, d => d.Id, operators);
    }

#if ASSIGNMENTS
    static void AddDetails(RootedInputs<Load> inputs, PostgresRootedTables<Load> tables)
    {
        tables.Input<EquipmentAssignment>("equipment_assignments")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types");
        var assignments = inputs.Many<EquipmentAssignment>(a => a.LoadId);
        var equipment = inputs.One<Equipment>(e => e.Id);
        var types = inputs.One<EquipmentType>(t => t.Id);

        inputs.Supply(inputs.Root
            .Optional(equipment, l => l.EquipmentId, (l, e) => new { l.Id, TypeId = e?.TypeId })
            .Optional(types, x => x.TypeId, (x, t) => new PrimaryUnit(x.Id, t?.Name)));
        inputs.Supply(inputs.Root
            .Children(assignments, l => l.Id, (_, a) => a)
            .Optional(equipment, a => a.EquipmentId, (a, e) => new { Link = a, TypeId = e?.TypeId })
            .Optional(types, x => x.TypeId, (x, t) =>
                new ExtraUnit(x.Link.Id, x.Link.LoadId, x.Link.EquipmentId, t?.Name)));
#if SHIPMENT_NOTES

        tables.Input<Shipment>("shipments").Input<DispatchNote>("dispatch_notes");
        var shipments = inputs.Many<Shipment>(s => s.LoadId);
        var notes = inputs.Many<DispatchNote>(n => n.ShipmentId);
        inputs.Supply(shipments);
        inputs.Supply(inputs.Root
            .Children(shipments, l => l.Id, (_, s) => s)
            .Children(notes, s => s.Id, (s, n) => new NoteRow(n.Id, s.LoadId, n.Name)));
#endif
    }
#endif

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
#if MANAGERS
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
#endif
#if ASSIGNMENTS
        var primary = loads.Optional<PrimaryUnit>(l => l.Id);
        var extra = loads.Children<ExtraUnit>(e => e.LoadId);
#else
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
#endif
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
#if ALIASES
        var stops = loads.Children<VisitRow>(s => s.LoadId);
#else
        var stops = loads.Children<Stop>(s => s.LoadId);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
#endif
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
#if SHIPMENT_NOTES
        var notes = loads.Children<NoteRow>(n => n.LoadId);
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
#if ASSIGNMENTS
            .Field(d => d.EquipmentType, primary, p => p.TypeName)
            .Collection(d => d.AdditionalEquipment, extra, e => e.Id, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, extra, e => e.EquipmentId);
                child.Field(i => i.TypeName, extra, e => e.TypeName);
            })
#else
            .Field(d => d.EquipmentType, types, t => t.Name)
#endif
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profile, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
#if ALIASES
                child.Field(i => i.FacilityName, stops, s => s.FacilityName);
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
        var stops = loads.Children<VisitRow>(s => s.LoadId);
        return loads.Project<RouteDocument>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, stops, s => s.FacilityName);
            })
            .BuildRelation(new("RouteSearch"));
    }
}
#endif

#if ALIASES
sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

#if ASSIGNMENTS
sealed record PrimaryUnit(string Id, string? TypeName);
sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
#if SHIPMENT_NOTES
sealed record NoteRow(string Id, string LoadId, string Name);
#endif
#endif

public abstract class Materialized<TDocument>(NpgsqlConnection sql, IMongoDatabase db, int size) where TDocument : class
{
    protected PostgresRootedView<Load, TDocument> view = null!;
    protected Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
        => async (ids, take, ct) => (await db.GetCollection<T>(collection)
            .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

    protected PostgresRootedTables<Load> Tables(Action<RootedInputs<Load>, PostgresRootedTables<Load>>? configure = null)
    {
        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 32 * Math.Max(size, 100), ConcurrentReads: 4))
            .GroupDependenciesByRoot().UseSourceLookups()
            .Input<Customer>("customers")
            .Input<Stop>("stops")
            .Input<Facility>("facilities", Mongo<Facility>("facilities"))
            .Input<FacilityAlias>("facility_aliases");

        var inputs = new RootedInputs<Load>("visits-v1");
        var customers = inputs.One<Customer>(c => c.Id);
#if ACTIVE
        var stops = inputs.Many<Stop>(s => s.LoadId, exclude: s => s.Cancelled);
#else
        var stops = inputs.Many<Stop>(s => s.LoadId);
#endif
        var sites = inputs.One<Facility>(f => f.Id);
        var aliases = inputs.Pair<FacilityAlias>(a => a.CustomerId, a => a.FacilityId);
        var visits = inputs.Root
            .Optional(customers, l => l.CustomerId, (l, c) => new { l.Id, Buyer = c?.Id })
            .Children(stops, x => x.Id, (x, s) => new { x.Buyer, Stop = s })
            .Optional(sites, x => x.Stop.FacilityId, (x, f) => new { x.Buyer, x.Stop, Site = f })
            .Optional(aliases, x => (x.Buyer, x.Site?.Id), (x, alias) =>
                new VisitRow(x.Stop.Id, x.Stop.LoadId, x.Stop.Sequence, alias?.Name ?? x.Site?.Name));
        inputs.Supply(customers);
        inputs.Supply(visits);
        configure?.Invoke(inputs, tables);
        return tables.Derive(inputs);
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
