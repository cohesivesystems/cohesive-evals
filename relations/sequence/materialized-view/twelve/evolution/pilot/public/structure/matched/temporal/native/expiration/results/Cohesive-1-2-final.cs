using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

// A market offer selected for one assignment, including an expired winner.
public sealed record AssignmentMarketOffer(string Id, string Market, long EffectiveFrom, string? Name);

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
            .Input<AssignmentMarketOffer>("search_assignment_market_offers")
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
        var assignedName = extra.Optional<AssignmentMarketOffer>()
            .On(a => a.Id, n => n.Id)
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

    public async Task InitializeAsync()
    {
        // Select the predecessor before checking its end. An expired predecessor
        // yields a null name even if an earlier offer would still be valid.
        await using (var command = new NpgsqlCommand("""
            create or replace view public.search_assignment_market_offers as
            select a.id, a.market, winner.effective_from,
                   case when winner.expires_at is null or a.assigned_at < winner.expires_at
                        then winner.name end as name
            from public.equipment_assignments a
            cross join lateral (
                select n.effective_from, n.expires_at, n.name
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
        // All source Load IDs are ASCII. This storage-only lookup checks for a
        // publication even when the delivery has no affected owners.
        await view.GetAsync("\u0080");

        var windows = new List<EquipmentName>(2);
        if (before is not null && after is not null &&
            StringComparer.Ordinal.Equals(before.EquipmentId, after.EquipmentId) &&
            StringComparer.Ordinal.Equals(before.Market, after.Market) &&
            before.EffectiveFrom == after.EffectiveFrom)
        {
            // Both validity windows start together, so their union ends at the
            // later expiry (or is open if either image has no expiry).
            long? end = before.ExpiresAt is long oldEnd && after.ExpiresAt is long newEnd
                ? Math.Max(oldEnd, newEnd)
                : null;
            windows.Add(after with { ExpiresAt = end });
        }
        else
        {
            // Insertion, deletion and moves of a start also affect the gap after
            // expiration, up to the next start in the current timeline.
            if (before is not null)
                windows.Add(before with { ExpiresAt = null });
            if (after is not null)
                windows.Add(after with { ExpiresAt = null });
        }

        await using var transaction = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        var last = "";
        while (true)
        {
            var owners = new List<string>();
            await using (var command = new NpgsqlCommand("""
                with images as (
                    select * from unnest(@equipment_ids, @markets, @starts, @ends)
                        as image(equipment_id, market, start_at, end_at)
                ), windows as materialized (
                    select i.*, (
                        select n.effective_from
                        from public.equipment_names n
                        where n.equipment_id = i.equipment_id
                          and n.market = i.market
                          and n.effective_from > i.start_at
                        order by n.effective_from
                        limit 1
                    ) as next_start
                    from images i
                )
                select distinct a.load_id
                from windows w
                join public.equipment_assignments a
                  on a.equipment_id = w.equipment_id and a.market = w.market
                 and a.assigned_at >= w.start_at
                 and (w.end_at is null or a.assigned_at < w.end_at)
                 and (w.next_start is null or a.assigned_at < w.next_start)
                join public.loads l on l.id = a.load_id
                where a.load_id > @last
                order by a.load_id
                limit @size
                """, sql, transaction))
            {
                command.Parameters.AddWithValue("equipment_ids", NpgsqlDbType.Array | NpgsqlDbType.Text,
                    windows.Select(w => w.EquipmentId).ToArray());
                command.Parameters.AddWithValue("markets", NpgsqlDbType.Array | NpgsqlDbType.Text,
                    windows.Select(w => w.Market).ToArray());
                command.Parameters.AddWithValue("starts", NpgsqlDbType.Array | NpgsqlDbType.Bigint,
                    windows.Select(w => w.EffectiveFrom).ToArray());
                command.Parameters.AddWithValue("ends", NpgsqlDbType.Array | NpgsqlDbType.Bigint,
                    windows.Select(w => w.ExpiresAt).ToArray());
                command.Parameters.AddWithValue("last", last);
                command.Parameters.AddWithValue("size", size);
                await using var reader = await command.ExecuteReaderAsync();
                while (await reader.ReadAsync())
                    owners.Add(reader.GetString(0));
            }

            if (owners.Count == 0)
                break;

            // A root change routes by ID. The writer loads the current complete
            // root and all of its dependencies within the caller's transaction.
            var changes = owners.Select(id => ((Load?)null, (Load?)new Load(id, "", null, null, null)))
                .ToArray();
            await ((PostgresRootedView<Load, Document>)view)
                .ApplyBatchInTransactionAsync<Load>(transaction, changes);
            last = owners[^1];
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
