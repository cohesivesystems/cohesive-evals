using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    static readonly RootedRelation<Document> Plan = Build();
    public sealed record LoadCust(string Id, string? CustomerId);
    public sealed record StopCtx(string Id, string LoadId, int Sequence, string? CustomerId, string FacilityId);
    public sealed record StopFac(string Id, string LoadId, int Sequence, string? CustomerId, string FacilityId, string? FacilityName, bool Found);
    public sealed record StopLabel(string Id, string LoadId, int Sequence, string? FacilityName);
    public sealed record NoteLabel(string Id, string ShipmentId, string LoadId, string Name);
    public sealed record PrimEq(string Id, string? TypeId);
    public sealed record PrimType(string Id, string? TypeName);
    public sealed record AssignEq(string Id, string LoadId, string EquipmentId, string? TypeId);
    public sealed record AssignLabel(string Id, string LoadId, string EquipmentId, string? TypeName);
    readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 16 * Math.Max(size, 100), ConcurrentReads: 4))
            .Input<Customer>("customers")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<EquipmentAssignment>("equipment_assignments")
            .Input<Stop>("stops")
            .Input<FacilityAlias>("facility_aliases")
            .Input<Facility>("facilities", Mongo<Facility>("facilities"))
            .GroupDependenciesByRoot().UseSourceLookups()
            .Table<Carrier>("carriers", c => c.Id)
            .Table<AccountManager>("account_managers", m => m.Id)
            .Input<Shipment>("shipments")
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Input<DispatchNote>("dispatch_notes")
            .Bind(Mongo<Preferences>("preferences"))
            .Bind(Mongo<Profile>("profiles"));
        view = tables.Derive(Graph()).Open(name, Plan, d => d.Id, operators);
    }


    static RootedInputs<Load> Graph()
    {
        var g = new RootedInputs<Load>("stop-labels-v4");
        var customers = g.One<Customer>(c => c.Id);
        var stops = g.Many<Stop>(s => s.LoadId, exclude: s => s.Cancelled);
        var facilities = g.One<Facility>(f => f.Id);
        var aliases = g.Pair<FacilityAlias>(a => a.CustomerId, a => a.FacilityId);
        g.Supply(g.Root.Optional(customers, r => r.CustomerId!, (r, c) => new LoadCust(r.Id, c?.Id))
            .Children(stops, x => x.Id, (x, s) => new StopCtx(s.Id, s.LoadId, s.Sequence, x.CustomerId, s.FacilityId))
            .Optional(facilities, x => x.FacilityId, (x, f) => new StopFac(x.Id, x.LoadId, x.Sequence, x.CustomerId, x.FacilityId, f?.Name, f != null))
            .Optional(aliases, x => (x.Found ? x.CustomerId! : null!, x.Found ? x.FacilityId : null!),
                (x, a) => new StopLabel(x.Id, x.LoadId, x.Sequence, x.Found ? (a != null ? a.Name : x.FacilityName) : null)));
        var equipment = g.One<Equipment>(e => e.Id);
        var types = g.One<EquipmentType>(t => t.Id);
        var assigns = g.Many<EquipmentAssignment>(a => a.LoadId);
        g.Supply(g.Root.Optional(equipment, r => r.EquipmentId!, (r, e) => new PrimEq(r.Id, e?.TypeId))
            .Optional(types, x => x.TypeId!, (x, t) => new PrimType(x.Id, t?.Name)));
        g.Supply(g.Root.Children(assigns, r => r.Id, (r, a) => a)
            .Optional(equipment, a => a.EquipmentId, (a, e) => new AssignEq(a.Id, a.LoadId, a.EquipmentId, e?.TypeId))
            .Optional(types, x => x.TypeId!, (x, t) => new AssignLabel(x.Id, x.LoadId, x.EquipmentId, t?.Name)));
        var ships = g.Many<Shipment>(s => s.LoadId);
        var dnotes = g.Many<DispatchNote>(n => n.ShipmentId);
        g.Supply(g.Root.Children(ships, r => r.Id, (_, s) => s)
            .Children(dnotes, s => s.Id, (s, n) => new NoteLabel(n.Id, s.Id, s.LoadId, n.Name)));
        g.Supply(ships);
        g.Supply(customers);
        return g;
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
        var types = loads.Optional<PrimType>(l => l.Id);
        var assigned = loads.Children<AssignLabel>(a => a.LoadId);
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
        var stops = loads.Children<StopLabel>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<NoteLabel>(n => n.LoadId);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carrier, c => c.Name)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Field(d => d.CustomerReference, customer, c => c.ExternalReference)
            .Field(d => d.AccountManagerName, manager, m => m.Name)
            .Field(d => d.EquipmentType, types, t => t.TypeName)
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profile, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, stops, s => s.FacilityName);
            })
            .Collection(d => d.AdditionalEquipment, assigned, a => a.Id, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, assigned, a => a.EquipmentId);
                child.Field(i => i.TypeName, assigned, a => a.TypeName);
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
    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await view.ApplyAsync(before, after);
    }
}



public sealed class RouteSearch
{
    static readonly RootedRelation<RouteDocument> Plan = Build();
    readonly PostgresRootedView<Load, RouteDocument> view;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 16 * Math.Max(size, 100), ConcurrentReads: 4))
            .Input<Customer>("customers")
            .Input<Stop>("stops")
            .Input<FacilityAlias>("facility_aliases")
            .Input<Facility>("facilities", Mongo<Facility>("facilities"))
            .GroupDependenciesByRoot().UseSourceLookups();
        view = tables.Derive(Graph()).Open("route_" + name, Plan, d => d.Id, operators);
    }

    static RootedInputs<Load> Graph()
    {
        var g = new RootedInputs<Load>("route-labels-v1");
        var customers = g.One<Customer>(c => c.Id);
        var stops = g.Many<Stop>(s => s.LoadId, exclude: s => s.Cancelled);
        var facilities = g.One<Facility>(f => f.Id);
        var aliases = g.Pair<FacilityAlias>(a => a.CustomerId, a => a.FacilityId);
        g.Supply(g.Root.Optional(customers, r => r.CustomerId!, (r, c) => new Search.LoadCust(r.Id, c?.Id))
            .Children(stops, x => x.Id, (x, s) => new Search.StopCtx(s.Id, s.LoadId, s.Sequence, x.CustomerId, s.FacilityId))
            .Optional(facilities, x => x.FacilityId, (x, f) => new Search.StopFac(x.Id, x.LoadId, x.Sequence, x.CustomerId, x.FacilityId, f?.Name, f != null))
            .Optional(aliases, x => (x.Found ? x.CustomerId! : null!, x.Found ? x.FacilityId : null!),
                (x, a) => new Search.StopLabel(x.Id, x.LoadId, x.Sequence, x.Found ? (a != null ? a.Name : x.FacilityName) : null)));
        g.Supply(customers);
        return g;
    }

    static RootedRelation<RouteDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var stops = loads.Children<Search.StopLabel>(s => s.LoadId);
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

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (!view.HandlesChange<T>()) return;
        await view.ApplyAsync(before, after);
    }
}
