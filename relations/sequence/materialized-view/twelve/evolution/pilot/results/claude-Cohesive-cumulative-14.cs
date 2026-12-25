using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

// Rows supplied by rooted paths. Each carries the owning Load ID.
public sealed record CarrierRow(string Id, string? Name);
public sealed record ProfileRow(string Id, string? Name);
public sealed record CustomerRow(string Id, string? Name, string? Reference);
public sealed record ManagerRow(string Id, string? Name);
public sealed record PreferenceRow(string Id, string? Name);
public sealed record EquipmentRow(string Id, string? TypeName);
public sealed record ExtraUnitRow(string LoadId, string AssignmentId, string EquipmentId, string? TypeName);
public sealed record NoteRow(string LoadId, string Id, string Name);
public sealed record VisitRow(string LoadId, string Id, int Sequence, string? FacilityName);

sealed record ShipCtx(string LoadId, Shipment Shipment);
sealed record CarrierCtx(string Id, Carrier? Carrier);
sealed record CustomerCtx(string Id, Customer? Customer);
sealed record EquipmentCtx(string Id, Equipment? Equipment);
sealed record ExtraCtx(string LoadId, EquipmentAssignment Assignment, Equipment? Equipment);
sealed record StopCtx(string LoadId, string? CustomerId, Stop Stop);
sealed record StopFacilityCtx(string LoadId, string? CustomerId, Stop Stop, Facility? Facility);
sealed record StopCustomerCtx(string LoadId, Stop Stop, Facility? Facility, Customer? Customer);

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
            .Input<Carrier>("carriers", null!)
            .Input<Customer>("customers", null!)
            .Input<AccountManager>("account_managers", null!)
            .Input<Equipment>("equipment", null!)
            .Input<EquipmentType>("equipment_types", null!)
            .Input<FacilityAlias>("facility_aliases", null!)
            .Input<EquipmentAssignment>("equipment_assignments", null!)
            .Input<Stop>("stops", null!)
            .Input<Shipment>("shipments", null!)
            .Input<TrackingEvent>("tracking_events", null!)
            .Input<DispatchNote>("dispatch_notes", null!)
            .Input<Facility>("facilities", Read<Facility>("facilities"))
            .Input<Preferences>("preferences", Read<Preferences>("preferences"))
            .Input<Profile>("profiles", Read<Profile>("profiles"))
            .Derive(Graph())
            .GroupDependenciesByRoot().UseSourceLookups().Open(name, Plan, d => d.Id, operators);
    }

    internal static RootedInputs<Load> Graph()
    {
        var g = new RootedInputs<Load>("search-v13");
        var carriers = g.One<Carrier>(c => c.Id);
        var profiles = g.One<Profile>(p => p.Id);
        var customers = g.One<Customer>(c => c.Id);
        var managers = g.One<AccountManager>(m => m.Id);
        var prefs = g.One<Preferences>(p => p.Id);
        var equipment = g.One<Equipment>(e => e.Id);
        var types = g.One<EquipmentType>(t => t.Id);
        var facilities = g.One<Facility>(f => f.Id);
        var aliases = g.Pair<FacilityAlias>(a => a.CustomerId, a => a.FacilityId);
        var stops = g.Many<Stop>(s => s.LoadId, s => s.Cancelled);
        var assignments = g.Many<EquipmentAssignment>(a => a.LoadId, null!);
        var shipments = g.Many<Shipment>(s => s.LoadId, null!);
        var events = g.Many<TrackingEvent>(e => e.LoadId, null!);
        var notes = g.Many<DispatchNote>(n => n.ShipmentId, null!);

        g.Supply(g.Root.Optional(carriers, r => r.CarrierId!, (r, c) => new CarrierRow(r.Id, c?.Name)));
        g.Supply(g.Root.Optional(carriers, r => r.CarrierId!, (r, c) => new CarrierCtx(r.Id, c))
            .Optional(profiles, x => x.Carrier?.Id!, (x, p) => new ProfileRow(x.Id, p?.Name)));
        g.Supply(g.Root.Optional(customers, r => r.CustomerId!, (r, c) => new CustomerRow(r.Id, c?.Name, c?.ExternalReference)));
        g.Supply(g.Root.Optional(customers, r => r.CustomerId!, (r, c) => new CustomerCtx(r.Id, c))
            .Optional(managers, x => x.Customer?.ManagerId!, (x, m) => new ManagerRow(x.Id, m?.Name)));
        g.Supply(g.Root.Optional(customers, r => r.CustomerId!, (r, c) => new CustomerCtx(r.Id, c))
            .Optional(prefs, x => x.Customer?.Id!, (x, p) => new PreferenceRow(x.Id, p?.Name)));
        g.Supply(g.Root.Optional(equipment, r => r.EquipmentId!, (r, e) => new EquipmentCtx(r.Id, e))
            .Optional(types, x => x.Equipment?.TypeId!, (x, t) => new EquipmentRow(x.Id, t?.Name)));
        g.Supply(g.Root.Children(assignments, r => r.Id, (r, a) => new ExtraCtx(r.Id, a, null))
            .Optional(equipment, x => x.Assignment.EquipmentId, (x, e) => x with { Equipment = e })
            .Optional(types, x => x.Equipment?.TypeId!, (x, t) =>
                new ExtraUnitRow(x.LoadId, x.Assignment.Id, x.Assignment.EquipmentId, t?.Name)));
        g.Supply(g.Root.Children(stops, r => r.Id, (r, s) => new StopCtx(r.Id, r.CustomerId, s))
            .Optional(facilities, x => x.Stop.FacilityId, (x, f) => new StopFacilityCtx(x.LoadId, x.CustomerId, x.Stop, f))
            .Optional(customers, x => x.CustomerId!, (x, c) => new StopCustomerCtx(x.LoadId, x.Stop, x.Facility, c))
            .Optional(aliases,
                x => (x.Customer?.Id!, x.Facility?.Id!),
                (x, a) => new VisitRow(x.LoadId, x.Stop.Id, x.Stop.Sequence,
                    x.Facility == null ? null : a != null ? a.Name : x.Facility.Name)));
        g.Supply(g.Root.Children(shipments, r => r.Id, (_, s) => s));
        g.Supply(g.Root.Children(events, r => r.Id, (_, e) => e));
        g.Supply(g.Root.Children(shipments, r => r.Id, (r, s) => new ShipCtx(r.Id, s))
            .Children(notes, x => x.Shipment.Id, (x, n) => new NoteRow(x.LoadId, n.Id, n.Name)));
        return g;
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<CarrierRow>(l => l.Id);
        var profile = loads.Optional<ProfileRow>(l => l.Id);
        var customer = loads.Optional<CustomerRow>(l => l.Id);
        var manager = loads.Optional<ManagerRow>(l => l.Id);
        var preferences = loads.Optional<PreferenceRow>(l => l.Id);
        var equipment = loads.Optional<EquipmentRow>(l => l.Id);
        var extras = loads.Children<ExtraUnitRow>(x => x.LoadId);
        var stops = loads.Children<VisitRow>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<NoteRow>(n => n.LoadId);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carrier, c => c.Name)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Field(d => d.CustomerReference, customer, c => c.Reference)
            .Field(d => d.AccountManagerName, manager, m => m.Name)
            .Field(d => d.EquipmentType, equipment, t => t.TypeName)
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profile, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, stops, s => s.FacilityName);
            })
            .Collection(d => d.AdditionalEquipment, extras, x => x.AssignmentId, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, extras, x => x.EquipmentId);
                child.Field(i => i.TypeName, extras, x => x.TypeName);
            })
            .Collection(d => d.Shipments, shipments, s => s.Id, i => i.Id,
                child => child.Field(i => i.Name, shipments, s => s.Name))
            .Collection(d => d.Events, events, e => e.Id, i => i.Id,
                child => child.Field(i => i.Name, events, e => e.Name))
            .Collection(d => d.Notes, notes, n => n.Id, i => i.Id,
                child => child.Field(i => i.Name, notes, n => n.Name))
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
            .Input<Customer>("customers", null!)
            .Input<FacilityAlias>("facility_aliases", null!)
            .Input<Stop>("stops", null!)
            .Input<Facility>("facilities", Read<Facility>("facilities"))
            .Derive(Graph())
            .GroupDependenciesByRoot().UseSourceLookups().Open(name + "_route", Plan, d => d.Id, operators);
    }

    static RootedInputs<Load> Graph()
    {
        var g = new RootedInputs<Load>("route-v1");
        var customers = g.One<Customer>(c => c.Id);
        var facilities = g.One<Facility>(f => f.Id);
        var aliases = g.Pair<FacilityAlias>(a => a.CustomerId, a => a.FacilityId);
        var stops = g.Many<Stop>(s => s.LoadId, s => s.Cancelled);

        g.Supply(g.Root.Optional(customers, r => r.CustomerId!, (r, c) => new CustomerRow(r.Id, c?.Name, c?.ExternalReference)));
        g.Supply(g.Root.Children(stops, r => r.Id, (r, s) => new StopCtx(r.Id, r.CustomerId, s))
            .Optional(facilities, x => x.Stop.FacilityId, (x, f) => new StopFacilityCtx(x.LoadId, x.CustomerId, x.Stop, f))
            .Optional(customers, x => x.CustomerId!, (x, c) => new StopCustomerCtx(x.LoadId, x.Stop, x.Facility, c))
            .Optional(aliases,
                x => (x.Customer?.Id!, x.Facility?.Id!),
                (x, a) => new VisitRow(x.LoadId, x.Stop.Id, x.Stop.Sequence,
                    x.Facility == null ? null : a != null ? a.Name : x.Facility.Name)));
        return g;
    }

    static RootedRelation<RouteDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<CustomerRow>(l => l.Id);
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
            .BuildRelation(new("RouteLoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class
        => view.HandlesChange<T>() ? view.ApplyAsync(before, after) : Task.CompletedTask;
}
