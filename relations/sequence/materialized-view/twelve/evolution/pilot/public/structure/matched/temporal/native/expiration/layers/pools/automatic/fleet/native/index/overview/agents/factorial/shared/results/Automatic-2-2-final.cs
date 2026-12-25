using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;

public static class LoadSearch
{
    public static RootedRelation<Document> Plan { get; } = Build();
    public static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoutes();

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

    public static IMaterializedView<RouteDocument> OpenRoutes(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<DispatchLabel>("dispatch_labels")
            .Input<LabelEdition>("label_editions")
            .Input<DispatchName>("dispatch_names")
            .Open(name, RoutePlan, d => d.Id, operators);

    static RootedRelation<RouteDocument> BuildRoutes()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var visits = Visits(loads, customer, s => !s.RouteHidden, includeDispatchLabels: true);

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
        Expression<Func<Stop, bool>> isVisible, bool includeDispatchLabels = false)
    {
        var stops = loads.Children<Stop>(s => s.LoadId).Where(isVisible);
        var sites = stops.Optional<Facility>(s => s.FacilityId);
        var aliases = loads.Optional<FacilityAlias>()
            .On(customer, c => c.Id, a => a.CustomerId)
            .On(sites, f => f.Id, a => a.FacilityId)
            .For(stops, s => s.Id);

        if (includeDispatchLabels)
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
                    dispatchNames.Row.Name ?? editions.Row.Name ?? labels.Row.Name ?? aliases.Row.Name ?? sites.Row.Name))
                .OrderBy(v => v.Sequence);
        }

        return stops.ProjectMany(s => new Visit(s.Id, s.Sequence, aliases.Row.Name ?? sites.Row.Name))
            .OrderBy(v => v.Sequence);
    }
}

public sealed partial record Document
{
    public IReadOnlyList<PoolSummary> EquipmentPools => AdditionalEquipment
        .GroupBy(a => a.Pool, StringComparer.Ordinal)
        .OrderBy(g => g.Key is null)
        .ThenBy(g => g.Key, StringComparer.Ordinal)
        .Select(g => new PoolSummary(
            Pool: g.Key,
            Assignments: g.Count(),
            Units: g.Select(a => a.EquipmentId).Distinct(StringComparer.Ordinal).Count(),
            NamedTypes: g.Select(a => a.TypeName).OfType<string>().Distinct(StringComparer.Ordinal).Count(),
            Unnamed: g.Count(a => a.TypeName is null)))
        .ToArray();
}

public sealed class FleetPools
{
    readonly IncrementalGroups<string, AssignedUnit, string?> groups = new(a => a.Pool);
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure units;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure namedTypes;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure unnamed;
    readonly Dictionary<string, PoolContribution[]> contributions = new(StringComparer.Ordinal);
    readonly Dictionary<PoolKey, PoolContention> contention = new();

    readonly record struct PoolKey(string? Name);
    readonly record struct PoolContribution(PoolKey Pool, string[] Units);

    sealed class PoolContention
    {
        public int Loads;
        public int SharedUnits;
        public readonly Dictionary<string, int> UnitLoads = new(StringComparer.Ordinal);
    }

    public FleetPools()
    {
        units = groups.CountDistinct(a => a.EquipmentId);
        namedTypes = groups.CountDistinct(a => a.TypeName);
        unnamed = groups.CountWhere(a => a.TypeName is null);
    }

    public void Replace(string loadId, Document? current)
    {
        var details = current?.AdditionalEquipment;
        var replacement = details is null || details.Count == 0
            ? Array.Empty<PoolContribution>()
            : details.GroupBy(a => a.Pool, StringComparer.Ordinal)
                .Select(g => new PoolContribution(new PoolKey(g.Key),
                    g.Select(a => a.EquipmentId).Distinct(StringComparer.Ordinal).ToArray()))
                .ToArray();

        groups.Replace(loadId, details);

        if (contributions.Remove(loadId, out var previous))
        {
            foreach (var contribution in previous)
            {
                var pool = contention[contribution.Pool];
                pool.Loads--;
                foreach (var unit in contribution.Units)
                {
                    int count = pool.UnitLoads[unit];
                    if (count == 2)
                        pool.SharedUnits--;
                    if (count == 1)
                        pool.UnitLoads.Remove(unit);
                    else
                        pool.UnitLoads[unit] = count - 1;
                }
                if (pool.Loads == 0)
                    contention.Remove(contribution.Pool);
            }
        }

        if (replacement.Length == 0)
            return;

        contributions.Add(loadId, replacement);
        foreach (var contribution in replacement)
        {
            if (!contention.TryGetValue(contribution.Pool, out var pool))
            {
                pool = new PoolContention();
                contention.Add(contribution.Pool, pool);
            }
            pool.Loads++;
            foreach (var unit in contribution.Units)
            {
                pool.UnitLoads.TryGetValue(unit, out int count);
                if (count == 1)
                    pool.SharedUnits++;
                pool.UnitLoads[unit] = count + 1;
            }
        }
    }

    public IReadOnlyList<PoolSummary> Snapshot()
        => groups.Snapshot((pool, counts) => new PoolSummary(
            Pool: pool,
            Assignments: counts.Count,
            Units: counts[units],
            NamedTypes: counts[namedTypes],
            Unnamed: counts[unnamed]));

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention()
        => groups.Snapshot((pool, _) =>
        {
            var counts = contention[new PoolKey(pool)];
            return (Pool: pool, Loads: counts.Loads, SharedUnits: counts.SharedUnits);
        });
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
    readonly IMaterializedView<RouteDocument> view = LoadSearch.OpenRoutes(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
