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
#if ASSIGNMENTS
            .Bind<PrimaryUnit>(async (ids, _, _) => (await EquipmentFor(ids, true)).Primary)
            .Bind<ExtraUnit>(async (ids, _, _) => (await EquipmentFor(ids, false)).Extra)
#else
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
#endif
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
#if SHIPMENT_NOTES
            .Bind<NoteRow>((ids, _, _) => Notes(ids))
#else
            .Table<DispatchNote>("dispatch_notes", n => n.LoadId)
#endif
            .Bind(Mongo<Preferences>("preferences"))
            .Bind(Mongo<Profile>("profiles"));
        view = tables.Open(name, Plan, d => d.Id, operators);
    }

#if ASSIGNMENTS
    // Both bindings request the entire root page. Serial reads let the second
    // consume the first's bounded result in either order. Never reuse across pages.
    (string[] Keys, bool Primary, EquipmentPage Data)? pending;
    async Task<EquipmentPage> EquipmentFor(IReadOnlyList<string> keys, bool primary)
    {
        var previous = pending;
        pending = null;
        if (previous is { } first && first.Primary != primary && first.Keys.SequenceEqual(keys))
            return first.Data;
        var result = await Units(keys);
        pending = (keys.ToArray(), primary, result);
        return result;
    }

    protected override void ClearPage() => pending = null;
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
public abstract class Materialized<TDocument>(NpgsqlConnection connection, IMongoDatabase database, int pageSize)
    : Inputs(connection, database, pageSize) where TDocument : class
{
    protected PostgresRootedView<Load, TDocument> view = null!;
    protected Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
        => async (ids, take, ct) => (await db.GetCollection<T>(collection)
            .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

    protected PostgresRootedTables<Load> Tables() =>
        PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
            new(Roots: size, SourceRows: 100, Dependencies: 16 * Math.Max(size, 100)))
            .Table<Customer>("customers", c => c.Id)
            .Bind<VisitRow>((ids, _, _) => Visits(ids))
            .GroupDependenciesByRoot().UseSourceLookups();

    protected virtual void ClearPage() { }
    public Task InitializeAsync() => view.InitializeAsync();
    public Task<TDocument?> GetAsync(string id) => view.GetAsync(id);
    public async Task BackfillAsync()
    {
        ClearPage();
        await view.BackfillAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        // A filtered delivery may have zero owners. Check publication even
        // when no SDK Apply call follows. Empty IDs cannot be load keys.
        await view.GetAsync(string.Empty);
#if ROUTES
        if (typeof(TDocument) == typeof(RouteDocument) &&
            (after ?? before) is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;
#endif
        ClearPage();
        await using var tx = await sql.BeginTransactionAsync();
        // Root notifications carry only identity. The SDK rereads the current rows.
        Task Refresh(string[] ids) => view.ApplyBatchInTransactionAsync<Load>(tx,
            ids.Select(id => ((Load?)null, (Load?)new Load(id, id, null, null, null))).ToArray());
        if (!await RefreshDerived(before, after, Refresh))
            await view.ApplyInTransactionAsync(tx, before, after);
        await tx.CommitAsync();
    }
}
#endif
