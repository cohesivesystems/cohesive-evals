using Cohesive.Adapters.MongoDB;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

// One current history winner per assignment, with an expired winner's name set to null.
public sealed record AssignmentEquipmentName(string Id, string Market, long EffectiveFrom, string? Name);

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
            .Input<AssignmentEquipmentName>("equipment_names_at_assignment")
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
        // Assignment-keyed winners let the SDK skip requests with no market or time.
        var assignedName = extra.Optional<AssignmentEquipmentName>()
            .On(a => a.Id, n => n.Id)
            .On(a => a.Market, n => n.Market)
            .AsOf(a => a.AssignedAt, n => n.EffectiveFrom);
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
            var labels = stops.Optional<DispatchLabel>(s => s.DispatchLabelId);
            var dispatchNames = stops.Optional<DispatchName>()
                .On(s => s.DispatchLabelId, n => n.LabelId)
                .AsOf(s => s.DispatchAt, n => n.EffectiveFrom);
            var editions = loads.Optional<LabelEdition>()
                .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
                .On(stops, s => s.DispatchLabelId, e => e.LabelId)
                .For(stops, s => s.Id);
            return stops.ProjectMany(s => new Visit(
                s.Id, s.Sequence, dispatchNames.Row.Name ?? editions.Row.Name ?? labels.Row.Name
                    ?? aliases.Row.Name ?? sites.Row.Name))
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
        // Select the predecessor before applying the expiry test. An expired
        // predecessor still supersedes every earlier offer in its partition.
        await using var command = new NpgsqlCommand("""
            do $$
            begin
                if to_regclass('public.equipment_names_at_assignment') is null
                    and to_regclass('public.equipment_assignments') is not null
                    and to_regclass('public.equipment_names') is not null then
                    create view public.equipment_names_at_assignment as
                    select a.id, a.market, winner.effective_from,
                        case when winner.expires_at is null or a.assigned_at < winner.expires_at
                             then winner.name end as name
                    from public.equipment_assignments a
                    join lateral (
                        select n.effective_from, n.expires_at, n.name
                        from public.equipment_names n
                        where n.equipment_id = a.equipment_id
                            and n.market = a.market
                            and n.effective_from <= a.assigned_at
                        order by n.effective_from desc
                        limit 1
                    ) winner on true
                    where a.market is not null and a.assigned_at is not null;
                end if;
            end;
            $$;
            """, sql);
        await command.ExecuteNonQueryAsync();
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
        if (before is null && after is null)
            throw new ArgumentException("At least one change image is required.");

        // This checks publication even when no assignment matches either image.
        // Load IDs are nonempty ASCII, so this key cannot identify a source load.
        await view.GetAsync("\u0080");

        bool sameStart = before is not null && after is not null
            && before.EquipmentId == after.EquipmentId
            && before.Market == after.Market
            && before.EffectiveFrom == after.EffectiveFrom;

        var writer = (PostgresRootedView<Load, Document>)view;
        await using var transaction = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        await using var command = new NpgsqlCommand("""
            with images(equipment_id, market, start_at, end_at) as (
                values (@before_equipment, @before_market, @before_start, @before_end),
                       (@after_equipment, @after_market, @after_start, @after_end)
            ),
            intervals as (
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
                where i.equipment_id is not null
            )
            select distinct l.id
            from intervals i
            join public.equipment_assignments a
                on a.equipment_id = i.equipment_id and a.market = i.market
                and a.assigned_at >= i.start_at
                and (i.end_at is null or a.assigned_at < i.end_at)
                and (i.next_start is null or a.assigned_at < i.next_start)
            join public.loads l on l.id = a.load_id
            where l.id > @last_id
            order by l.id
            limit @take
            """, sql, transaction);
        AddHistoryImage(command, "before", before, sameStart);
        AddHistoryImage(command, "after", after, sameStart);
        var cursor = command.Parameters.AddWithValue("last_id", NpgsqlDbType.Text, "");
        command.Parameters.AddWithValue("take", NpgsqlDbType.Integer, size);

        // Root changes use the image's ID and rebuild from the current source.
        // Keep all owner pages within one transaction, including SDK writes.
        while (true)
        {
            var changes = new List<(Load?, Load?)>();
            await using (var reader = await command.ExecuteReaderAsync())
            {
                while (await reader.ReadAsync())
                {
                    string id = reader.GetString(0);
                    changes.Add((null, new Load(id, "", null, null, null)));
                }
            }

            if (changes.Count == 0)
                break;

            await writer.ApplyBatchInTransactionAsync(transaction, changes);
            if (changes.Count < size)
                break;
            cursor.Value = changes[^1].Item2!.Id;
        }

        await transaction.CommitAsync();
    }

    static void AddHistoryImage(
        NpgsqlCommand command, string side, EquipmentName? image, bool restrictToExpiry)
    {
        command.Parameters.AddWithValue(side + "_equipment", NpgsqlDbType.Text,
            (object?)image?.EquipmentId ?? DBNull.Value);
        command.Parameters.AddWithValue(side + "_market", NpgsqlDbType.Text,
            (object?)image?.Market ?? DBNull.Value);
        command.Parameters.AddWithValue(side + "_start", NpgsqlDbType.Bigint,
            (object?)image?.EffectiveFrom ?? DBNull.Value);
        command.Parameters.AddWithValue(side + "_end", NpgsqlDbType.Bigint,
            (object?)(restrictToExpiry ? image?.ExpiresAt : null) ?? DBNull.Value);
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
