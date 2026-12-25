using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

public sealed record AssignmentMarketName(string Id, string Name);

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
            .Input<AssignmentMarketName>("search_equipment_names_by_assignment")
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
        var assignedName = extra.Optional<AssignmentMarketName>(a => a.Id);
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
        // The expiration predicate must be evaluated after selecting the latest start.
        // A gap following an expired offer therefore produces no name.
        await using var command = new NpgsqlCommand("""
            create or replace view public.search_equipment_names_by_assignment as
            select a.id, winner.name
            from public.equipment_assignments a
            join lateral (
                select n.name, n.expires_at
                from public.equipment_names n
                where n.equipment_id = a.equipment_id
                    and n.market = a.market
                    and n.effective_from <= a.assigned_at
                order by n.effective_from desc
                limit 1
            ) winner on true
            where a.market is not null and a.assigned_at is not null
                and (winner.expires_at is null or a.assigned_at < winner.expires_at)
            """, sql);
        await command.ExecuteNonQueryAsync();
        await view.InitializeAsync();
    }

    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class
        => typeof(T) == typeof(EquipmentName)
            ? ApplyEquipmentNameAsync(before as EquipmentName, after as EquipmentName)
            : view.ApplyAsync(before, after);

    async Task ApplyEquipmentNameAsync(EquipmentName? before, EquipmentName? after)
    {
        if (before is null && after is null)
            throw new ArgumentException("At least one change image is required.");

        // Same-start edits cover the union of the two validity windows. For
        // structural changes, even an expired predecessor shields earlier starts.
        if (before is not null && after is not null
            && string.Equals(before.EquipmentId, after.EquipmentId, StringComparison.Ordinal)
            && string.Equals(before.Market, after.Market, StringComparison.Ordinal)
            && before.EffectiveFrom == after.EffectiveFrom)
        {
            long? end = before.ExpiresAt is long oldEnd && after.ExpiresAt is long newEnd
                ? Math.Max(oldEnd, newEnd)
                : null;
            before = before with { ExpiresAt = end };
            after = null;
        }
        else
        {
            if (before is not null)
                before = before with { ExpiresAt = null };
            if (after is not null)
                after = after with { ExpiresAt = null };
        }

        // Check publication even when no assignment requests either interval.
        // This ID cannot belong to a load (the source IDs are ASCII).
        await view.GetAsync("\u00e9");

        var writer = (PostgresRootedView<Load, Document>)view;
        await using var transaction = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        await using var command = new NpgsqlCommand("""
            with windows as (
                select image.*, successor.effective_from as next_start
                from (values
                    (@old_equipment, @old_market, @old_start, @old_end),
                    (@new_equipment, @new_market, @new_start, @new_end)
                ) as image(equipment_id, market, effective_from, expires_at)
                left join lateral (
                    select n.effective_from
                    from public.equipment_names n
                    where n.equipment_id = image.equipment_id
                        and n.market = image.market
                        and n.effective_from > image.effective_from
                    order by n.effective_from
                    limit 1
                ) successor on true
                where image.equipment_id is not null
            )
            select distinct a.load_id
            from windows w
            join public.equipment_assignments a
                on a.equipment_id = w.equipment_id and a.market = w.market
                and a.assigned_at >= w.effective_from
                and (w.next_start is null or a.assigned_at < w.next_start)
                and (w.expires_at is null or a.assigned_at < w.expires_at)
            join public.loads l on l.id = a.load_id
            where a.load_id > @cursor
            order by a.load_id
            limit @page_size
            """, sql, transaction);
        AddWindow(command, "old", before);
        AddWindow(command, "new", after);
        var cursor = command.Parameters.AddWithValue("cursor", NpgsqlDbType.Text, string.Empty);
        command.Parameters.AddWithValue("page_size", NpgsqlDbType.Integer, size);

        while (true)
        {
            var changes = new List<(Load? Before, Load? After)>();
            await using (var reader = await command.ExecuteReaderAsync())
            {
                while (await reader.ReadAsync())
                {
                    // Root notifications carry the identity; the SDK reads the
                    // complete current root and its sources when refreshing.
                    var key = new Load(reader.GetString(0), string.Empty, null, null, null);
                    changes.Add((null, key));
                }
            }

            if (changes.Count == 0)
                break;

            await writer.ApplyBatchInTransactionAsync<Load>(transaction, changes, CancellationToken.None);
            if (changes.Count < size)
                break;
            cursor.Value = changes[^1].After!.Id;
        }

        await transaction.CommitAsync();
    }

    static void AddWindow(NpgsqlCommand command, string prefix, EquipmentName? image)
    {
        command.Parameters.AddWithValue(prefix + "_equipment", NpgsqlDbType.Text,
            (object?)image?.EquipmentId ?? DBNull.Value);
        command.Parameters.AddWithValue(prefix + "_market", NpgsqlDbType.Text,
            (object?)image?.Market ?? DBNull.Value);
        command.Parameters.AddWithValue(prefix + "_start", NpgsqlDbType.Bigint,
            (object?)image?.EffectiveFrom ?? DBNull.Value);
        command.Parameters.AddWithValue(prefix + "_end", NpgsqlDbType.Bigint,
            (object?)image?.ExpiresAt ?? DBNull.Value);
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
