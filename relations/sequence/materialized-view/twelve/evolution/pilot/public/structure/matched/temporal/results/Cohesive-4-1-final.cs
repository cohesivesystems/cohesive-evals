using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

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
            .Input<Shipment>("shipments")
            .Input<TrackingEvent>("tracking_events")
            .Input<DispatchNote>("dispatch_notes")
            .Input<Preferences>("preferences", db.Lookup)
            .Input<Profile>("profiles", db.Lookup)
            .Open(name, Plan, d => d.Id, operators);

    internal static PostgresRootedView<Load, RouteDocument> OpenRoute(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<DispatchLabel>("dispatch_labels")
            .Input<LabelEdition>("label_editions")
            .Input<EffectiveDispatchName>("route_dispatch_name_winners")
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
                new AssignedUnit(a.Id, a.EquipmentId, assignedType.Row.Name))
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
            var effectiveNames = stops.Optional<EffectiveDispatchName>(s => s.Id);
            var labels = stops.Optional<DispatchLabel>(s => s.DispatchLabelId);
            var editions = loads.Optional<LabelEdition>()
                .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
                .On(stops, s => s.DispatchLabelId, e => e.LabelId)
                .For(stops, s => s.Id);
            return stops.ProjectMany(s => new Visit(
                s.Id, s.Sequence, effectiveNames.Row.Name ?? editions.Row.Name ?? labels.Row.Name ?? aliases.Row.Name ?? sites.Row.Name))
                .OrderBy(v => v.Sequence);
        }

        return stops.ProjectMany(s => new Visit(s.Id, s.Sequence, aliases.Row.Name ?? sites.Row.Name))
            .OrderBy(v => v.Sequence);
    }
}

// The derived source has one row per visible stop with a qualifying version.
public sealed record EffectiveDispatchName(string Id, string Name);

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
    readonly PostgresRootedView<Load, RouteDocument> view = LoadSearch.OpenRoute(sql, db, name, size, operators);

    public async Task InitializeAsync()
    {
        await using var command = new NpgsqlCommand("""
            create or replace view public.route_dispatch_name_winners as
            select s.id, winner.name
            from public.stops s
            cross join lateral (
                select d.name
                from public.dispatch_names d
                where d.label_id = s.dispatch_label_id
                  and d.effective_from <= s.dispatch_at
                order by d.effective_from desc
                limit 1
            ) winner
            where not s.route_hidden
              and s.dispatch_label_id is not null
              and s.dispatch_at is not null
            """, sql);
        await command.ExecuteNonQueryAsync();
        await view.InitializeAsync();
    }

    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class
        => typeof(T) == typeof(DispatchName)
            ? ApplyDispatchNameAsync(before as DispatchName, after as DispatchName)
            : ((IMaterializedView<RouteDocument>)view).ApplyAsync(before, after);

    async Task ApplyDispatchNameAsync(DispatchName? before, DispatchName? after)
    {
        // An impossible source ID checks publication even for an empty impact set.
        await view.GetAsync("\u2603");
        await using var transaction = await sql.BeginTransactionAsync();
        string last = "";
        while (true)
        {
            // Both images describe intervals in the CURRENT committed timeline.
            // A null upper bound represents the unbounded final interval.
            await using var command = new NpgsqlCommand("""
                with images(label_id, effective_from) as (
                    select @old_label, @old_start
                    union
                    select @new_label, @new_start
                ), intervals as (
                    select i.label_id, i.effective_from,
                        (select d.effective_from
                         from public.dispatch_names d
                         where d.label_id = i.label_id
                           and d.effective_from > i.effective_from
                         order by d.effective_from
                         limit 1) as next_start
                    from images i
                    where i.label_id is not null
                ), owners as (
                    select distinct s.load_id collate "C" as load_id
                    from intervals i
                    join public.stops s on s.dispatch_label_id = i.label_id
                        and s.dispatch_at >= i.effective_from
                        and (i.next_start is null or s.dispatch_at < i.next_start)
                    where not s.route_hidden and s.load_id collate "C" > @last
                )
                select l.id
                from owners o
                join public.loads l on l.id = o.load_id
                order by l.id
                limit @size
                """, sql, transaction);
            command.Parameters.AddWithValue("old_label", NpgsqlDbType.Text, (object?)before?.LabelId ?? DBNull.Value);
            command.Parameters.AddWithValue("old_start", NpgsqlDbType.Bigint, (object?)before?.EffectiveFrom ?? DBNull.Value);
            command.Parameters.AddWithValue("new_label", NpgsqlDbType.Text, (object?)after?.LabelId ?? DBNull.Value);
            command.Parameters.AddWithValue("new_start", NpgsqlDbType.Bigint, (object?)after?.EffectiveFrom ?? DBNull.Value);
            command.Parameters.AddWithValue("last", NpgsqlDbType.Text, last);
            command.Parameters.AddWithValue("size", NpgsqlDbType.Integer, size);

            var changes = new List<(Load? Before, Load? After)>();
            await using (var reader = await command.ExecuteReaderAsync())
            {
                while (await reader.ReadAsync())
                {
                    last = reader.GetString(0);
                    // Root change routing uses only the identity. The view reads
                    // the complete current load and its dependencies itself.
                    changes.Add((null, new Load(last, "", null, null, null)));
                }
            }

            if (changes.Count == 0)
                break;

            await view.ApplyBatchInTransactionAsync<Load>(transaction, changes);
            if (changes.Count < size)
                break;
        }
        await transaction.CommitAsync();
    }
}
