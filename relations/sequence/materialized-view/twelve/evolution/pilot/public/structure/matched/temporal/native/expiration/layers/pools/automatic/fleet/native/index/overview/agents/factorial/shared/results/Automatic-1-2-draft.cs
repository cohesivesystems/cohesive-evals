using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;

public sealed partial record Document
{
    public IReadOnlyList<PoolSummary> EquipmentPools => AdditionalEquipment
        .GroupBy(a => a.Pool, StringComparer.Ordinal)
        .OrderBy(g => g.Key is null)
        .ThenBy(g => g.Key, StringComparer.Ordinal)
        .Select(g => new PoolSummary(
            g.Key,
            g.Count(),
            g.Select(a => a.EquipmentId).Distinct(StringComparer.Ordinal).Count(),
            g.Select(a => a.TypeName).OfType<string>().Distinct(StringComparer.Ordinal).Count(),
            g.Count(a => a.TypeName is null)))
        .ToArray();
}

public sealed class FleetPools
{
    readonly IncrementalGroups<string, AssignedUnit, string?> pools = new(a => a.Pool);
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure units;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure namedTypes;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure unnamed;
    readonly Dictionary<string, Dictionary<PoolKey, HashSet<string>>> loadUnits = new(StringComparer.Ordinal);
    readonly Dictionary<PoolKey, PoolContention> contention = new();

    readonly record struct PoolKey(string? Name);

    sealed class PoolContention
    {
        public int Loads;
        public int SharedUnits;
        public readonly Dictionary<string, int> UnitLoads = new(StringComparer.Ordinal);
    }

    public FleetPools()
    {
        units = pools.CountDistinct(a => a.EquipmentId);
        namedTypes = pools.CountDistinct(a => a.TypeName);
        unnamed = pools.CountWhere(a => a.TypeName is null);
    }

    public void Replace(string loadId, Document? current)
    {
        var assignments = current?.AdditionalEquipment;
        var replacement = new Dictionary<PoolKey, HashSet<string>>();
        if (assignments is not null)
        {
            foreach (var assignment in assignments)
            {
                var key = new PoolKey(assignment.Pool);
                if (!replacement.TryGetValue(key, out var equipment))
                {
                    equipment = new HashSet<string>(StringComparer.Ordinal);
                    replacement.Add(key, equipment);
                }
                equipment.Add(assignment.EquipmentId);
            }
        }

        pools.Replace(loadId, assignments);

        if (loadUnits.Remove(loadId, out var previous))
        {
            foreach (var (key, equipment) in previous)
            {
                var counts = contention[key];
                foreach (var id in equipment)
                {
                    int frequency = counts.UnitLoads[id];
                    if (frequency == 2)
                        counts.SharedUnits--;
                    if (frequency == 1)
                        counts.UnitLoads.Remove(id);
                    else
                        counts.UnitLoads[id] = frequency - 1;
                }
                if (--counts.Loads == 0)
                    contention.Remove(key);
            }
        }

        if (replacement.Count == 0)
            return;

        loadUnits.Add(loadId, replacement);
        foreach (var (key, equipment) in replacement)
        {
            if (!contention.TryGetValue(key, out var counts))
            {
                counts = new PoolContention();
                contention.Add(key, counts);
            }
            counts.Loads++;
            foreach (var id in equipment)
            {
                counts.UnitLoads.TryGetValue(id, out int frequency);
                if (frequency == 1)
                    counts.SharedUnits++;
                counts.UnitLoads[id] = frequency + 1;
            }
        }
    }

    public IReadOnlyList<PoolSummary> Snapshot() =>
        pools.Snapshot((pool, counts) => new PoolSummary(
            pool, counts.Count, counts[units], counts[namedTypes], counts[unnamed]));

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention() =>
        pools.Snapshot((pool, _) =>
        {
            var counts = contention[new PoolKey(pool)];
            return (pool, counts.Loads, counts.SharedUnits);
        });
}

public static class LoadSearch
{
    public static RootedRelation<Document> Plan { get; } = Build();
    public static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoute();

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

    public static IMaterializedView<RouteDocument> OpenRoute(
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
        var visits = Visits(loads, customer, s => !s.RouteHidden, useDispatchLabels: true);

        return loads.Project(l => new RouteDocument(
            l.Id, l.Reference, customer.Row.Name, visits.Items))
            .BuildRelation(new("RouteLoadSearch"));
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
        var visits = Visits(loads, customer, s => !s.Cancelled);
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
        RootedBranch<Load> loads, RootedBinding<Load, Customer> customer,
        Expression<Func<Stop, bool>> isVisible, bool useDispatchLabels = false)
    {
        var stops = loads.Children<Stop>(s => s.LoadId).Where(isVisible);
        var sites = stops.Optional<Facility>(s => s.FacilityId);
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(sites, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);

        if (useDispatchLabels)
        {
            var labels = stops.Optional<DispatchLabel>(s => s.DispatchLabelId);
            var editions = loads.Optional<LabelEdition>()
                .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
                .On(stops, s => s.DispatchLabelId, e => e.LabelId)
                .For(stops, s => s.Id);
            var dispatchNames = stops.Optional<DispatchName>()
                .On(s => s.DispatchLabelId, n => n.LabelId)
                .AsOf(s => s.DispatchAt, n => n.EffectiveFrom);
            return stops.ProjectMany(s => new Visit(
                    s.Id, s.Sequence,
                    dispatchNames.Row.Name ?? editions.Row.Name ?? labels.Row.Name ??
                    aliases.Row.Name ?? sites.Row.Name))
                .OrderBy(v => v.Sequence);
        }

        return stops.ProjectMany(s => new Visit(s.Id, s.Sequence, aliases.Row.Name ?? sites.Row.Name))
            .OrderBy(v => v.Sequence);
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
