using System.Linq.Expressions;
using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;

public sealed record StopDispatchName(string Id, string Name);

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
            .Input<StopDispatchName>("route_stop_dispatch_names")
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
            var dispatchNames = stops.Optional<StopDispatchName>(s => s.Id);
            var editions = loads.Optional<LabelEdition>()
                .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
                .On(stops, s => s.DispatchLabelId, e => e.LabelId)
                .For(stops, s => s.Id);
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

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
{
    readonly PostgresRootedView<Load, RouteDocument> view =
        (PostgresRootedView<Load, RouteDocument>)LoadSearch.OpenRoutes(sql, db, name, size, operators);

    public async Task InitializeAsync()
    {
        // One row per stop with a qualifying version. The adapter can fetch
        // winners by stop identity using its normal bounded SQL page reader.
        await using var command = new NpgsqlCommand("""
            create or replace view public.route_stop_dispatch_names as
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
              and s.dispatch_at is not null
              and s.dispatch_label_id is not null
            """, sql);
        await command.ExecuteNonQueryAsync();
        await view.InitializeAsync();
    }

    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        typeof(T) == typeof(DispatchName)
            ? ApplyDispatchNameAsync(before as DispatchName, after as DispatchName)
            : ((IMaterializedView<RouteDocument>)view).ApplyAsync(before, after);

    async Task ApplyDispatchNameAsync(DispatchName? before, DispatchName? after)
    {
        // Check publication even if neither interval currently has owners.
        // Source IDs are ASCII, so this key cannot identify a load.
        await view.GetAsync("\u0100");

        var images = new[] { before, after }.OfType<DispatchName>().ToArray();
        if (images.Length == 0)
            return;

        await using var transaction = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        var last = "";
        while (true)
        {
            var changes = new List<(Load?, Load?)>();
            await using (var command = new NpgsqlCommand("""
                with intervals as materialized (
                    select image.label_id, image.start_at,
                        (select d.effective_from
                         from public.dispatch_names d
                         where d.label_id = image.label_id
                           and d.effective_from > image.start_at
                         order by d.effective_from
                         limit 1) as end_at
                    from unnest(@labels, @starts) as image(label_id, start_at)
                )
                select distinct l.id
                from intervals i
                join public.stops s on s.dispatch_label_id = i.label_id
                    and s.dispatch_at >= i.start_at
                    and (i.end_at is null or s.dispatch_at < i.end_at)
                    and not s.route_hidden
                join public.loads l on l.id = s.load_id
                where l.id > @last
                order by l.id
                limit @size
                """, sql, transaction))
            {
                command.Parameters.AddWithValue("labels", images.Select(i => i.LabelId).ToArray());
                command.Parameters.AddWithValue("starts", images.Select(i => i.EffectiveFrom).ToArray());
                command.Parameters.AddWithValue("last", last);
                command.Parameters.AddWithValue("size", size);
                await using var reader = await command.ExecuteReaderAsync();
                while (await reader.ReadAsync())
                {
                    last = reader.GetString(0);
                    // A root invalidation needs only its identity. The rooted
                    // writer reads the complete current load and its sources.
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
