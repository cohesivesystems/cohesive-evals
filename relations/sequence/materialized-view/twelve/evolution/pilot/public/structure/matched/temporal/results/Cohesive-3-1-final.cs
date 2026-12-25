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
            .Input<Shipment>("shipments")
            .Input<TrackingEvent>("tracking_events")
            .Input<DispatchNote>("dispatch_notes")
            .Input<Preferences>("preferences", db.Lookup)
            .Input<Profile>("profiles", db.Lookup)
            .Open(name, Plan, d => d.Id, operators);

    internal static PostgresRootedView<Load, RouteDocument> OpenRoute(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => (PostgresRootedView<Load, RouteDocument>)Tables(sql, db, size)
            .Input<DispatchLabel>("dispatch_labels")
            .Input<LabelEdition>("label_editions")
            .Input<DispatchNameWinner>("dispatch_name_winners")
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
            var dispatchNames = stops.Optional<DispatchNameWinner>(s => s.Id);
            var editions = loads.Optional<LabelEdition>()
                .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
                .On(stops, s => s.DispatchLabelId, e => e.LabelId)
                .For(stops, s => s.Id);
            return stops.ProjectMany(s => new Visit(s.Id, s.Sequence,
                    dispatchNames.Row.Name ?? editions.Row.Name ?? labels.Row.Name ?? aliases.Row.Name ?? sites.Row.Name))
                .OrderBy(v => v.Sequence);
        }

        return stops.ProjectMany(s => new Visit(s.Id, s.Sequence, aliases.Row.Name ?? sites.Row.Name))
            .OrderBy(v => v.Sequence);
    }
}

// The SQL view exposes at most one winning historical name per visible stop.
public sealed record DispatchNameWinner(string Id, string Name);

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
            create or replace view public.dispatch_name_winners as
            select s.id, winner.name
            from public.stops s
            cross join lateral (
                select n.name
                from public.dispatch_names n
                where n.label_id = s.dispatch_label_id
                  and n.effective_from <= s.dispatch_at
                order by n.effective_from desc
                limit 1
            ) winner
            where not s.route_hidden
              and s.dispatch_label_id is not null
              and s.dispatch_at is not null
            """, sql);
        await command.ExecuteNonQueryAsync();
        await view.InitializeAsync(CancellationToken.None);
    }

    public Task BackfillAsync() => view.BackfillAsync(CancellationToken.None);
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id, CancellationToken.None);
    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        typeof(T) == typeof(DispatchName)
            ? ApplyDispatchNameAsync(before as DispatchName, after as DispatchName)
            : ((IMaterializedView<RouteDocument>)view).ApplyAsync(before, after);

    async Task ApplyDispatchNameAsync(DispatchName? before, DispatchName? after)
    {
        // All owner pages belong to a single delivery, including on failure.
        var images = new[] { before, after }.OfType<DispatchName>().ToArray();
        await using var transaction = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        string cursor = "";
        while (true)
        {
            await using var command = new NpgsqlCommand("""
                with intervals as materialized (
                    select i.label_id, i.start_at, (
                        select n.effective_from
                        from public.dispatch_names n
                        where n.label_id = i.label_id
                          and n.effective_from > i.start_at
                        order by n.effective_from
                        limit 1
                    ) as end_at
                    from unnest(@labels, @starts) as i(label_id, start_at)
                )
                select distinct l.id
                from intervals i
                join public.stops s on s.dispatch_label_id = i.label_id
                    and s.dispatch_at >= i.start_at
                    and (i.end_at is null or s.dispatch_at < i.end_at)
                join public.loads l on l.id = s.load_id
                where not s.route_hidden and l.id > @cursor
                order by l.id
                limit @size
                """, sql, transaction);
            command.Parameters.AddWithValue("labels", images.Select(i => i.LabelId).ToArray());
            command.Parameters.AddWithValue("starts", images.Select(i => i.EffectiveFrom).ToArray());
            command.Parameters.AddWithValue("cursor", cursor);
            command.Parameters.AddWithValue("size", size);

            var changes = new List<(Load?, Load?)>();
            await using (var reader = await command.ExecuteReaderAsync())
            {
                while (await reader.ReadAsync())
                {
                    cursor = reader.GetString(0);
                    // Root notifications use the identity to reread the current source.
                    changes.Add((null, new Load(cursor, "", null, null, null)));
                }
            }

            if (changes.Count == 0)
                break;

            await view.ApplyBatchInTransactionAsync<Load>(transaction, changes, CancellationToken.None);
            if (changes.Count < size)
                break;
        }

        await transaction.CommitAsync();

        // An empty owner set still requires an existing publication. This
        // ID is outside the source's ASCII ID domain.
        if (cursor.Length == 0)
            await view.GetAsync("\u0080", CancellationToken.None);
    }
}
