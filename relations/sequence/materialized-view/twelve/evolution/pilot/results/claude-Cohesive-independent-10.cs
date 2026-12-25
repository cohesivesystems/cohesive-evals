using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

sealed record CustomerCtx(string LoadId, string? CustomerId);
sealed record StopCtx(string Id, string LoadId, int Sequence, string FacilityId, string? CustomerId);
sealed record StopFacility(StopCtx Stop, string? Name, bool Exists);
public sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

public sealed class Search : ISearch
{
    static readonly RootedRelation<Document> Plan = Build();
    readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        var graph = new RootedInputs<Load>("wide-load-v10");
        var customers = graph.One<Customer>(c => c.Id);
        var stops = graph.Many<Stop>(s => s.LoadId);
        var facilities = graph.One<Facility>(f => f.Id);
        var aliases = graph.Pair<FacilityAlias>(a => a.CustomerId, a => a.FacilityId);
        graph.Supply(customers);
        graph.Supply(graph.Root.Optional(customers, l => l.CustomerId, (l, c) => new CustomerCtx(l.Id, c?.Id))
            .Children(stops, x => x.LoadId, (x, s) => new StopCtx(s.Id, s.LoadId, s.Sequence, s.FacilityId, x.CustomerId))
            .Optional(facilities, s => s.FacilityId, (s, f) => new StopFacility(s, f?.Name, f != null))
            .Optional(aliases, v => (v.Stop.CustomerId!, v.Exists ? v.Stop.FacilityId : null!),
                (v, a) => new VisitRow(v.Stop.Id, v.Stop.LoadId, v.Stop.Sequence,
                    v.Exists ? (a != null ? a.Name : v.Name) : null)));

        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 16 * Math.Max(size, 100), ConcurrentReads: 4))
            .Input<Customer>("customers")
            .Input<Stop>("stops")
            .Input<Facility>("facilities", Mongo<Facility>("facilities"))
            .Input<FacilityAlias>("facility_aliases")
            .Derive(graph)
            .GroupDependenciesByRoot().UseSourceLookups()
            .Table<Carrier>("carriers", c => c.Id)
            .Table<AccountManager>("account_managers", m => m.Id)
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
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
                child.Field(i => i.FacilityName, stops, f => f.FacilityName);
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


