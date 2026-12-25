using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

public sealed record EquipmentAssignmentName(string Id, string Name);

public static class LoadSearch
{
    public static RootedRelation<Document> Plan { get; } = Build();
    public static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoute();

    public static PostgresRootedView<Load, Document> Open(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => (PostgresRootedView<Load, Document>)Tables(sql, db, size)
            .Input<Carrier>("carriers")
            .Input<AccountManager>("account_managers")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<EquipmentAssignment>("equipment_assignments")
            .Input<EquipmentAssignmentName>("equipment_names_by_assignment")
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
        var assignedName = extra.Optional<EquipmentAssignmentName>(a => a.Id);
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
    readonly PostgresRootedView<Load, Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public async Task InitializeAsync()
    {
        // Select the predecessor first. Filtering its expiry inside the lateral
        // lookup would incorrectly revive an older offer.
        await using (var command = new NpgsqlCommand("""
            create or replace view public.equipment_names_by_assignment as
            select a.id, winner.name
            from public.equipment_assignments a
            cross join lateral (
                select n.name, n.expires_at
                from public.equipment_names n
                where n.equipment_id = a.equipment_id
                  and n.market = a.market
                  and n.effective_from <= a.assigned_at
                order by n.effective_from desc
                limit 1
            ) winner
            where a.market is not null and a.assigned_at is not null
              and (winner.expires_at is null or a.assigned_at < winner.expires_at)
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

    static IReadOnlyList<(string EquipmentId, string Market, long Start, long? End)> EquipmentNameWindows(
        EquipmentName? before, EquipmentName? after)
    {
        var windows = new List<(string EquipmentId, string Market, long Start, long? End)>();
        if (before is not null && after is not null &&
            before.EquipmentId == after.EquipmentId && before.Market == after.Market &&
            before.EffectiveFrom == after.EffectiveFrom)
        {
            long? end = before.ExpiresAt is long oldEnd && after.ExpiresAt is long newEnd
                ? Math.Max(oldEnd, newEnd)
                : null;
            windows.Add((before.EquipmentId, before.Market, before.EffectiveFrom, end));
        }
        else
        {
            // Removing or introducing a start can change the predecessor even
            // after that version's explicit expiration.
            if (before is not null)
                windows.Add((before.EquipmentId, before.Market, before.EffectiveFrom, null));
            if (after is not null)
                windows.Add((after.EquipmentId, after.Market, after.EffectiveFrom, null));
        }
        return windows;
    }

    async Task ApplyEquipmentNameAsync(EquipmentName? before, EquipmentName? after)
    {
        // A non-ASCII key cannot be a source Load ID. This checks publication
        // even when the changed interval has no owners, using only the store.
        await view.GetAsync("\u0080");

        var windows = EquipmentNameWindows(before, after);
        if (windows.Count == 0)
            return;

        await using var transaction = await sql.BeginTransactionAsync();
        string? cursor = null;
        while (true)
        {
            var owners = new List<(Load? Before, Load? After)>();
            await using (var command = new NpgsqlCommand("""
                with requested as (
                    select * from unnest(@equipment_ids, @markets, @starts, @ends)
                        as w(equipment_id, market, starts_at, expires_at)
                ), intervals as materialized (
                    select w.*, (
                        select n.effective_from
                        from public.equipment_names n
                        where n.equipment_id = w.equipment_id
                          and n.market = w.market
                          and n.effective_from > w.starts_at
                        order by n.effective_from
                        limit 1
                    ) as next_start
                    from requested w
                )
                select distinct a.load_id
                from intervals w
                join public.equipment_assignments a
                  on a.equipment_id = w.equipment_id and a.market = w.market
                 and a.assigned_at >= w.starts_at
                 and (w.expires_at is null or a.assigned_at < w.expires_at)
                 and (w.next_start is null or a.assigned_at < w.next_start)
                join public.loads l on l.id = a.load_id
                where (@cursor is null or a.load_id > @cursor)
                order by a.load_id
                limit @size
                """, sql, transaction))
            {
                command.Parameters.AddWithValue("equipment_ids", windows.Select(w => w.EquipmentId).ToArray());
                command.Parameters.AddWithValue("markets", windows.Select(w => w.Market).ToArray());
                command.Parameters.AddWithValue("starts", windows.Select(w => w.Start).ToArray());
                command.Parameters.AddWithValue("ends", NpgsqlDbType.Array | NpgsqlDbType.Bigint,
                    windows.Select(w => w.End).ToArray());
                command.Parameters.AddWithValue("cursor", NpgsqlDbType.Text, (object?)cursor ?? DBNull.Value);
                command.Parameters.AddWithValue("size", size);
                await using var reader = await command.ExecuteReaderAsync();
                while (await reader.ReadAsync())
                {
                    cursor = reader.GetString(0);
                    // Root change routing uses the ID. The view reads the full,
                    // current Load and related sources when rebuilding it.
                    owners.Add((null, new Load(cursor, "", null, null, null)));
                }
            }

            if (owners.Count == 0)
                break;
            await view.ApplyBatchInTransactionAsync<Load>(transaction, owners);
            if (owners.Count < size)
                break;
        }
        await transaction.CommitAsync();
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
