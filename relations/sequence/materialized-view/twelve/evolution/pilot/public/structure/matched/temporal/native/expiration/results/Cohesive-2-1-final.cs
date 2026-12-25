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
    public static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoutes();

    public static IMaterializedView<Document> Open(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<Carrier>("carriers")
            .Input<AccountManager>("account_managers")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<EquipmentAssignment>("equipment_assignments")
            .Input<AssignmentEquipmentName>("equipment_assignment_names")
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
    readonly IMaterializedView<Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public async Task InitializeAsync()
    {
        // Select the predecessor before testing its expiry. An expired name
        // becomes null even if an older offer would still be valid.
        await using (var command = new NpgsqlCommand("""
            create or replace view public.equipment_assignment_names as
            select a.id, a.id as assignment_id, a.market, winner.effective_from,
                case when winner.expires_at is null or a.assigned_at < winner.expires_at
                     then winner.name end as name
            from public.equipment_assignments a
            cross join lateral (
                select n.name, n.effective_from, n.expires_at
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

    async Task ApplyEquipmentNameAsync(EquipmentName? before, EquipmentName? after)
    {
        var writer = (PostgresRootedView<Load, Document>)view;
        await using var transaction = await sql.BeginTransactionAsync();

        // There can be no affected owners, so check publication independently
        // of whether the subsequent SDK refresh has any roots to process.
        await using (var publication = new NpgsqlCommand("""
            select exists (
                select 1 from public.cohesive_root_generations
                where name = @name and revision = @revision and last_root is null
            )
            """, sql, transaction))
        {
            publication.Parameters.AddWithValue("name", name);
            publication.Parameters.AddWithValue("revision", writer.Revision);
            if (await publication.ExecuteScalarAsync() is not true)
                throw new InvalidOperationException("No published generation for this view revision.");
        }

        var intervals = EquipmentNameIntervals(before, after);

        await using var owners = new NpgsqlCommand("""
            with intervals as (
                select i.equipment_id, i.market, i.start_at,
                    least(i.expires_at, (
                        select min(n.effective_from)
                        from public.equipment_names n
                        where n.equipment_id = i.equipment_id
                          and n.market = i.market
                          and n.effective_from > i.start_at
                    )) as end_at
                from unnest(@equipment_ids, @markets, @starts, @ends)
                    as i(equipment_id, market, start_at, expires_at)
            )
            select distinct a.load_id
            from intervals i
            join public.equipment_assignments a
              on a.equipment_id = i.equipment_id
             and a.market = i.market
             and a.assigned_at >= i.start_at
             and (i.end_at is null or a.assigned_at < i.end_at)
            join public.loads l on l.id = a.load_id
            where a.load_id > @last
            order by a.load_id
            limit @size
            """, sql, transaction);
        owners.Parameters.AddWithValue("equipment_ids", intervals.Select(i => i.EquipmentId).ToArray());
        owners.Parameters.AddWithValue("markets", intervals.Select(i => i.Market).ToArray());
        owners.Parameters.AddWithValue("starts", intervals.Select(i => i.EffectiveFrom).ToArray());
        owners.Parameters.AddWithValue("ends", NpgsqlDbType.Array | NpgsqlDbType.Bigint,
            intervals.Select(i => i.ExpiresAt).ToArray());
        var last = owners.Parameters.AddWithValue("last", "");
        owners.Parameters.AddWithValue("size", size);

        while (true)
        {
            var changes = new List<(Load? Before, Load? After)>();
            await using (var reader = await owners.ExecuteReaderAsync())
            {
                while (await reader.ReadAsync())
                {
                    var id = reader.GetString(0);
                    // Root change routing uses the identity. The SDK reads
                    // the full current Load and its related rows for refresh.
                    changes.Add((null, new Load(id, "", null, null, null)));
                    last.Value = id;
                }
            }

            if (changes.Count == 0)
                break;

            await writer.ApplyBatchInTransactionAsync<Load>(transaction, changes, CancellationToken.None);
            if (changes.Count < size)
                break;
        }

        await transaction.CommitAsync();
    }

    static EquipmentName[] EquipmentNameIntervals(EquipmentName? before, EquipmentName? after)
    {
        if (before is not null && after is not null &&
            before.EquipmentId == after.EquipmentId &&
            before.Market == after.Market &&
            before.EffectiveFrom == after.EffectiveFrom)
        {
            // Both validity windows start together. Their union ends at the
            // later expiry, or has no explicit end if either image is open.
            long? end = before.ExpiresAt is long oldEnd && after.ExpiresAt is long newEnd
                ? Math.Max(oldEnd, newEnd) : null;
            return [after with { ExpiresAt = end }];
        }

        // Creating or removing a start also changes the predecessor in
        // any gap after expiry, so cover the entire successor interval.
        return new[] { before, after }.OfType<EquipmentName>()
            .Select(i => i with { ExpiresAt = null }).ToArray();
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
