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

    protected PostgresRootedTables<Load> Tables()
    {
        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 32 * Math.Max(size, 100), ConcurrentReads: 4))
            .GroupDependenciesByRoot().UseSourceLookups();
#if ACTIVE
        var inputs = tables.Compose("active-stops");
        var stops = inputs.Table<Stop>("stops", s => s.LoadId, exclude: s => s.Cancelled);
#else
        var inputs = tables.Compose("all-stops");
        var stops = inputs.Table<Stop>("stops", s => s.LoadId);
#endif
        var customers = inputs.Table<Customer>("customers", c => c.Id);
        var sites = inputs.External<Facility>("facilities", f => f.Id, Mongo<Facility>("facilities"));
        var aliases = inputs.Pairs<FacilityAlias>("facility_aliases", a => a.CustomerId, a => a.FacilityId);
#if ASSIGNMENTS
        var details = typeof(TDocument) == typeof(Document) ? Details(inputs) : null;
#endif
        inputs.Read(async page =>
        {
            var clients = await page.Lookup(customers, l => [l.CustomerId]);
            page.Bind(clients.Values);
            var visits = await page.Children(stops, l => [l.Id]);
            var places = await page.Lookup(sites, l => visits[l.Id].Select(s => s.FacilityId));
            var labels = await page.Lookup(aliases, l => l.CustomerId is { } c && clients.ContainsKey(c)
                ? visits[l.Id].Where(s => places.ContainsKey(s.FacilityId)).Select(s => (c, s.FacilityId))
                : Enumerable.Empty<(string, string)>());

            string? Name(Load load, Stop stop)
            {
                var alias = load.CustomerId is { } c ? labels.GetValueOrDefault((c, stop.FacilityId))?.Name : null;
                return alias ?? places.GetValueOrDefault(stop.FacilityId)?.Name;
            }
            page.Bind(page.Roots.SelectMany(l => visits[l.Id].Select(s =>
                new VisitRow(s.Id, l.Id, s.Sequence, Name(l, s)))));
#if ASSIGNMENTS
            if (details != null) await details(page);
#endif
        });
        return tables;
    }

#if ASSIGNMENTS
    static Func<PostgresRootPage<Load>, Task> Details(PostgresRootedTables<Load>.PagePlan inputs)
    {
        var assignments = inputs.Table<EquipmentAssignment>("equipment_assignments", a => a.LoadId);
        var equipment = inputs.Table<Equipment>("equipment", e => e.Id);
        var types = inputs.Table<EquipmentType>("equipment_types", t => t.Id);
#if SHIPMENT_NOTES
        var shipments = inputs.Table<Shipment>("shipments", s => s.LoadId);
        var notes = inputs.Table<DispatchNote>("dispatch_notes", n => n.ShipmentId);
#endif
        return async page =>
        {
            var links = await page.Children(assignments, l => [l.Id]);
            IEnumerable<string?> Keys(Load l) => links[l.Id].Select(a => a.EquipmentId).Append(l.EquipmentId);
            var units = await page.Lookup(equipment, Keys);
            var kinds = await page.Lookup(types, l => Keys(l).OfType<string>()
                .Select(id => units.GetValueOrDefault(id)?.TypeId));
            string? Name(string? id) => id != null && units.TryGetValue(id, out var unit)
                ? kinds.GetValueOrDefault(unit.TypeId)?.Name : null;
            page.Bind(page.Roots.Select(l => new PrimaryUnit(l.Id, Name(l.EquipmentId))));
            page.Bind(links.SelectMany(g => g).Select(a =>
                new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, Name(a.EquipmentId))));
#if SHIPMENT_NOTES
            var shipped = await page.Children(shipments, l => [l.Id]);
            var memos = await page.Children(notes, l => shipped[l.Id].Select(s => s.Id));
            var rows = shipped.SelectMany(g => g);
            page.Bind(rows);
            page.Bind(rows.SelectMany(s => memos[s.Id].Select(n => new NoteRow(n.Id, s.LoadId, n.Name))));
#endif
        };
    }
#endif

    public Task InitializeAsync() => view.InitializeAsync();
    public Task<TDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task BackfillAsync() => view.BackfillAsync();

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
#if ROUTES
        if (typeof(TDocument) == typeof(RouteDocument) &&
            (after ?? before) is not (Load or Customer or Stop or Facility or FacilityAlias))
            return Task.CompletedTask;
#endif
        return view.ApplyAsync(before, after);
    }
}
#endif
