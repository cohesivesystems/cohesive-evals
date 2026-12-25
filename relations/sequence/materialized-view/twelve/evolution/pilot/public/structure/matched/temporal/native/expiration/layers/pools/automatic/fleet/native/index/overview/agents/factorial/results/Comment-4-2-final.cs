using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;

public static class LoadSearch
{
    public static RootedRelation<Document> Plan { get; } = Build();
    static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoute();

    public static IMaterializedView<Document> Open(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<Carrier>("carriers")
            .Input<AccountManager>("account_managers")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<EquipmentAssignment>("equipment_assignments")
            .Input<EquipmentName>("equipment_names")
            .Input<UnitName>("unit_names")
            .Input<MarketName>("market_names")
            .Input<EquipmentPool>("equipment_pools")
            .Input<Shipment>("shipments")
            .Input<TrackingEvent>("tracking_events")
            .Input<DispatchNote>("dispatch_notes")
            .Input<Preferences>("preferences", db.Lookup)
            .Input<Profile>("profiles", db.Lookup)
            .Open(name, Plan, d => d.Id, operators);

    internal static IMaterializedView<RouteDocument> OpenRoute(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<DispatchLabel>("dispatch_labels")
            .Input<LabelEdition>("label_editions")
            .Input<DispatchName>("dispatch_names")
            .Open(name, RoutePlan, d => d.Id, operators);

    static RootedRelation<RouteDocument> BuildRoute()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.RouteHidden);
        var visits = Visits(loads, customer, stops, useDispatchLabels: true);

        return loads.Project(l => new RouteDocument(l.Id, l.Reference, customer.Row.Name, visits.Items))
            .BuildRelation(new("RouteSearch"));
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = customer.Optional<AccountManager>(c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = equipment.Optional<EquipmentType>(e => e.TypeId);
        var extra = loads.Children<EquipmentAssignment>(a => a.LoadId);
        var unit = extra.Optional<Equipment>(a => a.EquipmentId);
        var assignedType = unit.Optional<EquipmentType>(e => e.TypeId);
        var assignedName = extra.Optional<EquipmentName>()
            .On(a => a.EquipmentId, n => n.EquipmentId)
            .On(a => a.Market, n => n.Market)
            .AsOf(a => a.AssignedAt, n => n.EffectiveFrom, n => n.ExpiresAt);
        var unitName = extra.Optional<UnitName>()
            .On(a => a.EquipmentId, n => n.EquipmentId)
            .AsOf(a => a.AssignedAt, n => n.EffectiveFrom, n => n.ExpiresAt);
        var marketName = extra.Optional<MarketName>()
            .On(a => a.Market, n => n.Market)
            .AsOf(a => a.AssignedAt, n => n.EffectiveFrom, n => n.ExpiresAt);
        var pool = extra.Optional<EquipmentPool>()
            .On(a => a.EquipmentId, p => p.EquipmentId)
            .AsOf(a => a.AssignedAt, p => p.EffectiveFrom, p => p.ExpiresAt);
        var preferences = customer.Optional<Preferences>(c => c.Id);
        var profile = carrier.Optional<Profile>(c => c.Id);
        var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
        var visits = Visits(loads, customer, stops, useDispatchLabels: false);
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
            CustomerReference: customer.Row.ExternalReference
            , AccountManagerName: manager.Row.Name
            , AdditionalEquipment: extra.Select(a =>
                new AssignedUnit(a.Id, a.EquipmentId,
                    assignedName.Row.Name ?? unitName.Row.Name ?? marketName.Row.Name ?? assignedType.Row.Name,
                    pool.Row.Name))
        )).BuildRelation(new("WideLoadSearch"));
    }


    static PostgresRootedTables<Load> Tables(NpgsqlConnection sql, IMongoDatabase db, int size) =>
        PostgresRootedView.ForIndexedSources<Load>(sql, "loads", size)
            .Input<Customer>("customers")
            .Input<Stop>("stops")
            .Input<FacilityAlias>("facility_aliases")
            .Input<Facility>("facilities", db.Lookup);

    static RootedCollection<Visit> Visits(
        RootedBranch<Load> loads, RootedBinding<Load, Customer> customer, RootedChildren<Load, Stop> stops,
        bool useDispatchLabels)
    {
        var sites = stops.Optional<Facility>(s => s.FacilityId);
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(sites, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);
        if (useDispatchLabels)
        {
            var labels = stops.Optional<DispatchLabel>(s => s.DispatchLabelId);
            var dispatchNames = stops.Optional<DispatchName>()
                .On(s => s.DispatchLabelId, n => n.LabelId)
                .AsOf(s => s.DispatchAt, n => n.EffectiveFrom);
            var editions = loads.Optional<LabelEdition>()
                .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
                .On(stops, s => s.DispatchLabelId, e => e.LabelId)
                .For(stops, s => s.Id);
            return stops.ProjectMany(s => new Visit(
                s.Id, s.Sequence, dispatchNames.Row.Name ?? editions.Row.Name ?? labels.Row.Name
                    ?? aliases.Row.Name ?? sites.Row.Name))
                .OrderBy(v => v.Sequence);
        }

        return stops.ProjectMany(s => new Visit(s.Id, s.Sequence, aliases.Row.Name ?? sites.Row.Name))
            .OrderBy(v => v.Sequence);
    }
}

public sealed partial record Document
{
    public IReadOnlyList<PoolSummary> EquipmentPools => AdditionalEquipment
        .GroupBy(unit => unit.Pool, StringComparer.Ordinal)
        .OrderBy(group => group.Key is null)
        .ThenBy(group => group.Key, StringComparer.Ordinal)
        .Select(group => new PoolSummary(
            Pool: group.Key,
            Assignments: group.Count(),
            Units: group.Select(unit => unit.EquipmentId).Distinct(StringComparer.Ordinal).Count(),
            NamedTypes: group.Select(unit => unit.TypeName).OfType<string>().Distinct(StringComparer.Ordinal).Count(),
            Unnamed: group.Count(unit => unit.TypeName is null)))
        .ToArray();
}

public sealed class FleetPools
{
    readonly Dictionary<string, AssignedUnit[]> loads = new(StringComparer.Ordinal);
    readonly SortedDictionary<string, PoolTotals> pools = new(StringComparer.Ordinal);
    PoolTotals? unnamedPool;

    public void Replace(string loadId, Document? current)
    {
        if (loads.Remove(loadId, out var previous))
        {
            foreach (var unit in previous)
                Remove(unit);
        }

        if (current is null || current.AdditionalEquipment.Count == 0)
            return;

        // AssignedUnit is immutable, but the caller may reuse the list itself.
        var units = current.AdditionalEquipment.ToArray();
        loads.Add(loadId, units);
        foreach (var unit in units)
        {
            PoolTotals totals;
            if (unit.Pool is null)
                totals = unnamedPool ??= new PoolTotals();
            else if (!pools.TryGetValue(unit.Pool, out totals!))
            {
                totals = new PoolTotals();
                pools.Add(unit.Pool, totals);
            }

            totals.Add(unit);
        }
    }

    public IReadOnlyList<PoolSummary> Snapshot()
    {
        var result = new PoolSummary[pools.Count + (unnamedPool is null ? 0 : 1)];
        int index = 0;
        foreach (var (pool, totals) in pools)
            result[index++] = totals.Summarize(pool);
        if (unnamedPool is not null)
            result[index] = unnamedPool.Summarize(null);
        return result;
    }

    void Remove(AssignedUnit unit)
    {
        var totals = unit.Pool is null ? unnamedPool! : pools[unit.Pool];
        totals.Remove(unit);
        if (totals.Assignments == 0)
        {
            if (unit.Pool is null)
                unnamedPool = null;
            else
                pools.Remove(unit.Pool);
        }
    }

    sealed class PoolTotals
    {
        readonly Dictionary<string, int> units = new(StringComparer.Ordinal);
        readonly Dictionary<string, int> types = new(StringComparer.Ordinal);
        int unnamed;

        public int Assignments { get; private set; }

        public void Add(AssignedUnit unit)
        {
            Assignments++;
            Increment(units, unit.EquipmentId);
            if (unit.TypeName is null)
                unnamed++;
            else
                Increment(types, unit.TypeName);
        }

        public void Remove(AssignedUnit unit)
        {
            Assignments--;
            Decrement(units, unit.EquipmentId);
            if (unit.TypeName is null)
                unnamed--;
            else
                Decrement(types, unit.TypeName);
        }

        public PoolSummary Summarize(string? pool) =>
            new(pool, Assignments, units.Count, types.Count, unnamed);

        static void Increment(Dictionary<string, int> counts, string key)
        {
            counts.TryGetValue(key, out int count);
            counts[key] = count + 1;
        }

        static void Decrement(Dictionary<string, int> counts, string key)
        {
            int count = counts[key];
            if (count == 1)
                counts.Remove(key);
            else
                counts[key] = count - 1;
        }
    }
}

// The fixed evaluation contract constructs these types and returns Task without counts.
public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators) : ISearch
{
    readonly IMaterializedView<Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
{
    readonly IMaterializedView<RouteDocument> view = LoadSearch.OpenRoute(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
