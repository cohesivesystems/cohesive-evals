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
    public static RootedRelation<RouteDocument> RoutePlan { get; } = BuildRoute();

    public sealed record Winner(string Id, string Name);
    public static PostgresRootedView<Load,Document> Open(
        NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        => Tables(sql, db, size)
            .Input<Carrier>("carriers")
            .Input<AccountManager>("account_managers")
            .Input<Equipment>("equipment")
            .Input<EquipmentType>("equipment_types")
            .Input<EquipmentAssignment>("equipment_assignments")
            .Input<Winner>("assignment_winners")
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
        var assignedName = extra.Optional<Winner>(a => a.Id);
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
    readonly PostgresRootedView<Load,Document> view = LoadSearch.Open(sql, db, name, size, operators);

    public async Task InitializeAsync()
    {
        await using var cmd = new NpgsqlCommand("""
            create or replace view assignment_winners as
            select a.id,w.name from equipment_assignments a join lateral (
                select n.name,n.expires_at from equipment_names n
                where n.equipment_id=a.equipment_id and n.market=a.market and n.effective_from<=a.assigned_at
                order by n.effective_from desc limit 1
            ) w on w.expires_at is null or a.assigned_at<w.expires_at
            """,sql);
        await cmd.ExecuteNonQueryAsync();
        await view.InitializeAsync();
    }
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if ((after ?? before) is not EquipmentName)
        {
            await ((IMaterializedView<Document>)view).ApplyAsync(before,after);
            return;
        }
        var versions = new object?[] {before,after}.OfType<EquipmentName>().ToArray();
        var narrow = versions.Length == 2 && versions[0].EquipmentId == versions[1].EquipmentId
            && versions[0].Market == versions[1].Market && versions[0].EffectiveFrom == versions[1].EffectiveFrom;
        var intervals = versions.Select(n => new { unit=n.EquipmentId, zone=n.Market, since=n.EffectiveFrom,
            until_at=narrow ? n.ExpiresAt : null });
        await using var tx = await sql.BeginTransactionAsync();
        _ = await view.GetAsync("");
        var cursor = "";
        while (true)
        {
            await using var cmd = new NpgsqlCommand("""
                select root from (
                    select distinct l.id as root from equipment_assignments a join loads l on l.id=a.load_id
                    join jsonb_to_recordset($1::jsonb) as v(unit text, zone text, since bigint, until_at bigint)
                      on a.equipment_id=v.unit and a.market=v.zone and a.assigned_at>=v.since
                      and (v.until_at is null or a.assigned_at<v.until_at)
                    where not exists (select 1 from equipment_names n
                        where n.equipment_id=v.unit and n.market=v.zone and n.effective_from>v.since
                        and n.effective_from<=a.assigned_at)
                ) owners where root>$2 order by root limit $3
                """, sql, tx);
            cmd.Parameters.AddWithValue(System.Text.Json.JsonSerializer.Serialize(intervals));
            cmd.Parameters.AddWithValue(cursor);
            cmd.Parameters.AddWithValue(size);
            var batch = new List<(Load?, Load?)>();
            await using (var rows = await cmd.ExecuteReaderAsync())
                while (await rows.ReadAsync())
                {
                    cursor = rows.GetString(0);
                    batch.Add((null, new Load(cursor, "", null, null, null)));
                }
            if (batch.Count == 0) break;
            await view.ApplyBatchInTransactionAsync<Load>(tx, batch);
        }
        await tx.CommitAsync();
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
