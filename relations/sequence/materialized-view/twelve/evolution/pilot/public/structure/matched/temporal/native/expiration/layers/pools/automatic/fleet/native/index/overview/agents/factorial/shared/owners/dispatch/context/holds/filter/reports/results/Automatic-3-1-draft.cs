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
            .Input<EquipmentHold>("equipment_holds")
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
        var visits = Visits(loads, customer, s => !s.RouteHidden, useDispatchLabels: true);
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
        var hold = extra.Optional<EquipmentHold>()
            .On(a => a.EquipmentId, h => h.EquipmentId)
            .AsOf(a => a.AssignedAt, h => h.EffectiveFrom, h => h.ExpiresAt);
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
                    pool.Row.Name,
                    hold.Row.Name))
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
            return stops.ProjectMany(s => new Visit(s.Id, s.Sequence,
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
        .GroupBy(unit => unit.Pool, StringComparer.Ordinal)
        .OrderBy(group => group.Key is null)
        .ThenBy(group => group.Key, StringComparer.Ordinal)
        .Select(group => new PoolSummary(
            Pool: group.Key,
            Assignments: group.Count(),
            Units: group.Select(unit => unit.EquipmentId).Distinct(StringComparer.Ordinal).Count(),
            NamedTypes: group.Select(unit => unit.TypeName)
                .OfType<string>().Distinct(StringComparer.Ordinal).Count(),
            Unnamed: group.Count(unit => unit.TypeName is null)))
        .ToArray();
}

public sealed class FleetPools
{
    readonly IncrementalGroups<string, AssignedUnit, string?> groups = new(unit => unit.Pool);
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure units;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure namedTypes;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure unnamed;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure loads;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure sharedUnits;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure escalatedUnits;
    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure criticalUnits;
    readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>
        .WithContext<string?> dispatchGroups = new((carrier, unit) => (carrier, unit.Pool),
            where: unit => unit.HoldReason is null);
    readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>.Measure dispatchLoads;
    readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>.Measure dispatchUnnamed;
    readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>.Measure sharedUnnamedUnits;
    readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>.Measure escalatedUnnamedUnits;
    readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>.Measure criticalUnnamedUnits;
    static readonly GroupOrder<(string? Carrier, string? Pool)> dispatchOrder =
        GroupOrder<(string? Carrier, string? Pool)>.By(key => key.Carrier).ThenBy(key => key.Pool);

    public FleetPools()
    {
        units = groups.CountDistinct(unit => unit.EquipmentId);
        namedTypes = groups.CountDistinct(unit => unit.TypeName);
        unnamed = groups.CountWhere(unit => unit.TypeName is null);
        loads = groups.CountOwners();
        sharedUnits = groups.CountDistinctByOwnerThreshold(unit => unit.EquipmentId, minimumOwners: 2);
        escalatedUnits = groups.CountDistinctByOwnerThreshold(unit => unit.EquipmentId, minimumOwners: 3);
        criticalUnits = groups.CountDistinctByOwnerThreshold(unit => unit.EquipmentId, minimumOwners: 4);
        dispatchLoads = dispatchGroups.CountOwners();
        dispatchUnnamed = dispatchGroups.CountWhere(unit => unit.TypeName is null);
        sharedUnnamedUnits = dispatchGroups.CountDistinctByOwnerThreshold(
            unit => unit.TypeName is null ? unit.EquipmentId : null, minimumOwners: 2);
        escalatedUnnamedUnits = dispatchGroups.CountDistinctByOwnerThreshold(
            unit => unit.TypeName is null ? unit.EquipmentId : null, minimumOwners: 3);
        criticalUnnamedUnits = dispatchGroups.CountDistinctByOwnerThreshold(
            unit => unit.TypeName is null ? unit.EquipmentId : null, minimumOwners: 4);
    }

    public void Replace(string loadId, Document? current)
    {
        groups.Replace(loadId, current?.AdditionalEquipment);
        dispatchGroups.Replace(loadId, current?.CarrierName,
            current is not null && current.Stops.Count >= 2 ? current.AdditionalEquipment : null);
    }

    public IReadOnlyList<PoolSummary> Snapshot() =>
        groups.Snapshot((pool, counts) => new PoolSummary(
            Pool: pool,
            Assignments: counts.Count,
            Units: counts[units],
            NamedTypes: counts[namedTypes],
            Unnamed: counts[unnamed]));

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention() =>
        Contention(2);

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention(int minimumLoads)
    {
        var measure = minimumLoads switch
        {
            2 => sharedUnits,
            3 => escalatedUnits,
            4 => criticalUnits,
            _ => throw new ArgumentOutOfRangeException(nameof(minimumLoads))
        };
        return groups.Snapshot((pool, counts) =>
            (Pool: pool, Loads: counts[loads], SharedUnits: counts[measure]));
    }

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch() =>
        Dispatch(2);

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch(int minimumLoads)
    {
        var measure = minimumLoads switch
        {
            2 => sharedUnnamedUnits,
            3 => escalatedUnnamedUnits,
            4 => criticalUnnamedUnits,
            _ => throw new ArgumentOutOfRangeException(nameof(minimumLoads))
        };
        return dispatchGroups.Snapshot((key, counts) => (
            Carrier: key.Carrier,
            Pool: key.Pool,
            Loads: counts[dispatchLoads],
            UnnamedAssignments: counts[dispatchUnnamed],
            SharedUnnamedUnits: counts[measure]), dispatchOrder);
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
