using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

public sealed record AssignmentEquipmentName(
    string Id, string AssignmentId, string Market, long EffectiveFrom, string? Name);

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
            .Input<AssignmentEquipmentName>("equipment_names_by_assignment")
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
        // The assignment-keyed SQL view selects the predecessor before checking expiry.
        // Keep the market and instant in the lookup so absent fields skip acquisition.
        var assignedName = extra.Optional<AssignmentEquipmentName>()
            .On(a => a.Id, n => n.AssignmentId)
            .On(a => a.Market, n => n.Market)
            .AsOf(a => a.AssignedAt, n => n.EffectiveFrom);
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
                new AssignedUnit(a.Id, a.EquipmentId, assignedName.Row.Name ?? assignedType.Row.Name))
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

// The fixed evaluation contract constructs these types and returns Task without counts.
public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators) : ISearch
{
    readonly IMaterializedView<Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public async Task InitializeAsync()
    {
        await using (var command = new NpgsqlCommand("""
            create or replace view public.equipment_names_by_assignment as
            select a.id, a.id as assignment_id, a.market, winner.effective_from,
                case when winner.expires_at is null or a.assigned_at < winner.expires_at
                    then winner.name end as name
            from public.equipment_assignments a
            cross join lateral (
                select n.effective_from, n.name, n.expires_at
                from public.equipment_names n
                where n.equipment_id = a.equipment_id
                    and n.market = a.market
                    and n.effective_from <= a.assigned_at
                order by n.effective_from desc
                limit 1
            ) winner
            where a.market is not null and a.assigned_at is not null
            """, sql))
        {
            await command.ExecuteNonQueryAsync();
        }
        await view.InitializeAsync();
    }

    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        typeof(T) == typeof(EquipmentName)
            ? ApplyEquipmentNameAsync(before as EquipmentName, after as EquipmentName)
            : view.ApplyAsync(before, after);

    sealed record OfferWindow(string EquipmentId, string Market, long Start, long? End);

    static OfferWindow[] OfferWindows(EquipmentName? before, EquipmentName? after)
    {
        if (before is not null && after is not null &&
            before.EquipmentId == after.EquipmentId && before.Market == after.Market &&
            before.EffectiveFrom == after.EffectiveFrom)
        {
            // Both windows share a start, so their union ends at the later expiry.
            long? end = before.ExpiresAt is long oldEnd && after.ExpiresAt is long newEnd
                ? Math.Max(oldEnd, newEnd)
                : null;
            return [new(before.EquipmentId, before.Market, before.EffectiveFrom, end)];
        }

        // A changed start or partition can affect the predecessor even in an expiry gap.
        return new[] { before, after }.OfType<EquipmentName>()
            .Select(n => new OfferWindow(n.EquipmentId, n.Market, n.EffectiveFrom, null))
            .ToArray();
    }

    async Task ApplyEquipmentNameAsync(EquipmentName? before, EquipmentName? after)
    {
        var windows = OfferWindows(before, after);
        if (windows.Length == 0)
            throw new ArgumentException("At least one change image is required.");

        // Exercise the SDK publication check even when the intervals contain no owners.
        // Load IDs are ASCII, so this key cannot identify a document.
        await view.GetAsync("\u0100");

        var writer = (PostgresRootedView<Load, Document>)view;
        await using var transaction = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        var cursor = string.Empty;
        while (true)
        {
            var ids = await EquipmentNameOwnersAsync(transaction, windows, cursor);
            if (ids.Count == 0)
                break;

            // Root deliveries use only the identity to request a current-state refresh.
            // Each page is staged in the same transaction as all other owner pages.
            var changes = ids.Select(id => ((Load?)null,
                (Load?)new Load(id, string.Empty, null, null, null))).ToArray();
            await writer.ApplyBatchInTransactionAsync<Load>(transaction, changes, CancellationToken.None);
            cursor = ids[^1];
            if (ids.Count < size)
                break;
        }
        await transaction.CommitAsync();
    }

    async Task<List<string>> EquipmentNameOwnersAsync(
        NpgsqlTransaction transaction, OfferWindow[] windows, string cursor)
    {
        await using var command = new NpgsqlCommand("""
            with requested as (
                select * from unnest(@equipment_ids, @markets, @starts, @ends)
                    as w(equipment_id, market, start_at, expires_at)
            ), intervals as (
                select w.equipment_id, w.market, w.start_at,
                    least(w.expires_at, (
                        select n.effective_from
                        from public.equipment_names n
                        where n.equipment_id = w.equipment_id and n.market = w.market
                            and n.effective_from > w.start_at
                        order by n.effective_from
                        limit 1
                    )) as end_at
                from requested w
            )
            select distinct a.load_id
            from intervals w
            join public.equipment_assignments a on a.equipment_id = w.equipment_id
                and a.market = w.market and a.assigned_at >= w.start_at
                and (w.end_at is null or a.assigned_at < w.end_at)
            join public.loads l on l.id = a.load_id
            where a.load_id > @cursor
            order by a.load_id
            limit @size
            """, sql, transaction);
        command.Parameters.AddWithValue("equipment_ids", windows.Select(w => w.EquipmentId).ToArray());
        command.Parameters.AddWithValue("markets", windows.Select(w => w.Market).ToArray());
        command.Parameters.AddWithValue("starts", windows.Select(w => w.Start).ToArray());
        command.Parameters.AddWithValue("ends", NpgsqlDbType.Array | NpgsqlDbType.Bigint,
            windows.Select(w => w.End).ToArray());
        command.Parameters.AddWithValue("cursor", cursor);
        command.Parameters.AddWithValue("size", size);

        var ids = new List<string>();
        await using var reader = await command.ExecuteReaderAsync();
        while (await reader.ReadAsync())
            ids.Add(reader.GetString(0));
        return ids;
    }
}

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
{
    readonly IMaterializedView<RouteDocument> view = LoadSearch.OpenRoute(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
