using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Materialized<Document>, ISearch
{
    static readonly RootedRelation<Document> Plan = Build();

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, size)
    {
        var tables = Tables((inputs, t) =>
            {
                t.Input<EquipmentAssignment>("equipment_assignments");
                var units = inputs.One<Equipment>(e => e.Id);
                var kinds = inputs.One<EquipmentType>(k => k.Id);
                var assigns = inputs.Many<EquipmentAssignment>(a => a.LoadId);
                var rows = inputs.Root
                    .Children(assigns, l => l.Id, (_, a) => a)
                    .Optional(units, a => a.EquipmentId, (a, u) => new { a, u })
                    .Optional(kinds, x => x.u?.TypeId, (x, k) =>
                        new AssignedRow(x.a.Id, x.a.LoadId, x.a.EquipmentId, k?.Name));
                inputs.Supply(rows);
            })
            .Table<Carrier>("carriers", c => c.Id)
            .Table<AccountManager>("account_managers", m => m.Id)
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Table<DispatchNote>("dispatch_notes", n => n.LoadId)
            .Bind(Mongo<Preferences>("preferences"))
            .Bind(Mongo<Profile>("profiles"));
        view = tables.Open(name, Plan, d => d.Id, operators);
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
        var assigned = loads.Children<AssignedRow>(a => a.LoadId);
        var stops = loads.Children<VisitRow>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<DispatchNote>(n => n.LoadId);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carrier, c => c.Name)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Field(d => d.CustomerReference, customer, c => c.ExternalReference)
            .Field(d => d.AccountManagerName, manager, m => m.Name)
            .Field(d => d.EquipmentType, types, t => t.Name)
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
}


sealed record AssignedRow(string Id, string LoadId, string EquipmentId, string? TypeName);
sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);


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
        var stops = inputs.Many<Stop>(s => s.LoadId);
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
        return view.ApplyAsync(before, after);
    }
}
