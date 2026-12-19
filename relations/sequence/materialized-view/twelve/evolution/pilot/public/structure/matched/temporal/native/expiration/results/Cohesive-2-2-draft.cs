using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

public sealed record EquipmentAssignmentWithOffer(
    string Id, string LoadId, string EquipmentId, string? Market, long? AssignedAt, string? OfferName);

public static class LoadSearch
{
    public static RootedRelation<Document> Plan { get; } = Build();
    public static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoutes();

    public static PostgresRootedView<Load, Document> Open(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<Carrier>("carriers")
            .Input<AccountManager>("account_managers")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<EquipmentAssignmentWithOffer>("equipment_assignments_with_offer")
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
        var extra = loads.Children<EquipmentAssignmentWithOffer>(a => a.LoadId);
        var unit = extra.Optional<Equipment>(a => a.EquipmentId);
        var assignedType = unit.Optional<EquipmentType>(e => e.TypeId);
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
                new AssignedUnit(a.Id, a.EquipmentId, a.OfferName ?? assignedType.Row.Name))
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

// The fixed evaluation contract constructs these types and returns Task without counts.
public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators) : ISearch
{
    readonly PostgresRootedView<Load, Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public async Task InitializeAsync()
    {
        // Select the predecessor before testing expiry, so an expired winner
        // cannot expose an older offer. A scalar lookup preserves every assignment.
        await using (var command = new NpgsqlCommand("""
            create or replace view public.equipment_assignments_with_offer as
            select a.id, a.load_id, a.equipment_id, a.market, a.assigned_at,
                   (select case when n.expires_at is null or a.assigned_at < n.expires_at
                                then n.name end
                    from public.equipment_names n
                    where n.equipment_id = a.equipment_id
                      and n.market = a.market
                      and n.effective_from <= a.assigned_at
                    order by n.effective_from desc
                    limit 1) as offer_name
            from public.equipment_assignments a
            """, sql))
        {
            await command.ExecuteNonQueryAsync();
        }
        await view.InitializeAsync(CancellationToken.None);
    }

    public Task BackfillAsync() => view.BackfillAsync(CancellationToken.None);
    public Task<Document?> GetAsync(string id) => view.GetAsync(id, CancellationToken.None);

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (typeof(T) == typeof(EquipmentAssignment))
            return view.ApplyAsync(AssignmentImage(before as EquipmentAssignment),
                AssignmentImage(after as EquipmentAssignment), CancellationToken.None);

        if (typeof(T) == typeof(EquipmentName))
            return ApplyEquipmentNameAsync(before as EquipmentName, after as EquipmentName);

        return ((IMaterializedView<Document>)view).ApplyAsync(before, after);
    }

    static EquipmentAssignmentWithOffer? AssignmentImage(EquipmentAssignment? assignment) =>
        assignment is null ? null : new EquipmentAssignmentWithOffer(
            assignment.Id, assignment.LoadId, assignment.EquipmentId,
            assignment.Market, assignment.AssignedAt, null);

    async Task ApplyEquipmentNameAsync(EquipmentName? before, EquipmentName? after)
    {
        if (before is null && after is null)
            throw new ArgumentException("At least one equipment name image is required.");

        // Check publication even when the interval has no owners. Source IDs
        // are ASCII, so this key cannot identify a stored Load.
        await view.GetAsync("\u2603", CancellationToken.None);

        var windows = new List<(EquipmentName Image, long? End)>();
        if (before is not null && after is not null &&
            before.EquipmentId == after.EquipmentId &&
            before.Market == after.Market &&
            before.EffectiveFrom == after.EffectiveFrom)
        {
            long? end = before.ExpiresAt is long oldEnd && after.ExpiresAt is long newEnd
                ? Math.Max(oldEnd, newEnd)
                : null;
            windows.Add((before, end));
        }
        else
        {
            // Changing the set of starts can change the predecessor throughout
            // its interval, including the gap after its explicit expiry.
            if (before is not null)
                windows.Add((before, null));
            if (after is not null)
                windows.Add((after, null));
        }

        await using var transaction = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        await using var command = new NpgsqlCommand("""
            with requested as (
                select *
                from unnest(@equipment_ids, @markets, @starts, @ends)
                    as r(equipment_id, market, effective_from, expires_at)
            ), intervals as materialized (
                select r.*,
                       (select min(n.effective_from)
                        from public.equipment_names n
                        where n.equipment_id = r.equipment_id
                          and n.market = r.market
                          and n.effective_from > r.effective_from) as next_start
                from requested r
            )
            select distinct l.id
            from intervals i
            join public.equipment_assignments a
              on a.equipment_id = i.equipment_id
             and a.market = i.market
             and a.assigned_at >= i.effective_from
             and (i.next_start is null or a.assigned_at < i.next_start)
             and (i.expires_at is null or a.assigned_at < i.expires_at)
            join public.loads l on l.id = a.load_id
            where l.id > @last_id
            order by l.id
            limit @page_size
            """, sql, transaction);
        command.Parameters.AddWithValue("equipment_ids", NpgsqlDbType.Array | NpgsqlDbType.Text,
            windows.Select(w => w.Image.EquipmentId).ToArray());
        command.Parameters.AddWithValue("markets", NpgsqlDbType.Array | NpgsqlDbType.Text,
            windows.Select(w => w.Image.Market).ToArray());
        command.Parameters.AddWithValue("starts", NpgsqlDbType.Array | NpgsqlDbType.Bigint,
            windows.Select(w => w.Image.EffectiveFrom).ToArray());
        command.Parameters.AddWithValue("ends", NpgsqlDbType.Array | NpgsqlDbType.Bigint,
            windows.Select(w => w.End).ToArray());
        var lastId = command.Parameters.AddWithValue("last_id", NpgsqlDbType.Text, "");
        command.Parameters.AddWithValue("page_size", NpgsqlDbType.Integer, size);

        while (true)
        {
            var changes = new List<(Load? Before, Load? After)>();
            await using (var reader = await command.ExecuteReaderAsync())
            {
                while (await reader.ReadAsync())
                {
                    var id = reader.GetString(0);
                    // Root routing uses only the ID. The view reads the complete
                    // current Load and all its related sources during refresh.
                    changes.Add((null, new Load(id, "", null, null, null)));
                }
            }

            if (changes.Count == 0)
                break;

            lastId.Value = changes[^1].After!.Id;
            await view.ApplyBatchInTransactionAsync<Load>(transaction, changes, CancellationToken.None);
            if (changes.Count < size)
                break;
        }

        await transaction.CommitAsync();
    }
}

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
{
    readonly IMaterializedView<RouteDocument> view = LoadSearch.OpenRoutes(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}
