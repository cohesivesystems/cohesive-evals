using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Materialized<Document>, ISearch
{
    static readonly RootedRelation<Document> Plan = Build();

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, size)
    {
        var tables = Tables()
            .Table<Carrier>("carriers", c => c.Id)
            .Table<AccountManager>("account_managers", m => m.Id)
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Table<DispatchNote>("dispatch_notes", n => n.LoadId)
            .Bind(Mongo<Preferences>("preferences"))
            .Bind(Mongo<Profile>("profiles"));
        ConfigurePage(tables.Compose("visits-and-equipment-v1"));
        view = tables.Open(name, Plan, d => d.Id, operators);
    }

    void ConfigurePage(PostgresRootedTables<Load>.PagePlan plan)
    {
        var customers = plan.Table<Customer>("customers", c => c.Id);
        var stops = plan.Table<Stop>("stops", s => s.LoadId);
        var facilities = plan.External<Facility>("facilities", f => f.Id, Mongo<Facility>("facilities"));
        var aliases = plan.Pairs<FacilityAlias>("facility_aliases", a => a.CustomerId, a => a.FacilityId);
        var assignments = plan.Table<EquipmentAssignment>("equipment_assignments", a => a.LoadId);
        var equipment = plan.Table<Equipment>("equipment", e => e.Id);
        var types = plan.Table<EquipmentType>("equipment_types", t => t.Id);

        plan.Read(async page =>
        {
            var buyers = await page.Lookup(customers, load => OptionalKey(load.CustomerId));
            var visits = await page.Children(stops, load => [load.Id]);
            var sites = await page.Lookup(facilities, load => visits[load.Id].Select(stop => stop.FacilityId));
            var siteNames = await page.Lookup(aliases, load =>
                load.CustomerId is { } buyer && buyers.ContainsKey(buyer)
                    ? visits[load.Id].Where(stop => sites.ContainsKey(stop.FacilityId))
                        .Select(stop => (buyer, stop.FacilityId))
                    : []);

            page.BindLookup(buyers);
            page.Bind(page.Roots.SelectMany(load => visits[load.Id].Select(stop =>
            {
                string? name = sites.GetValueOrDefault(stop.FacilityId)?.Name;
                if (load.CustomerId is { } buyer &&
                    siteNames.TryGetValue((buyer, stop.FacilityId), out var alias))
                    name = alias.Name;
                return new VisitRow(stop.Id, stop.LoadId, stop.Sequence, name);
            })));

            var additional = await page.Children(assignments, load => [load.Id]);
            // Keep both paths on the same per-source read and record their keys for each load.
            var unitKeys = page.Roots.ToDictionary(load => load.Id,
                load => additional[load.Id].Select(a => a.EquipmentId)
                    .Concat(OptionalKey(load.EquipmentId)).Distinct(StringComparer.Ordinal).ToArray(),
                StringComparer.Ordinal);
            var units = await page.Lookup(equipment, load => unitKeys[load.Id]);
            var unitTypes = await page.Lookup(types, load => unitKeys[load.Id]
                .SelectMany(id => OptionalKey(units.GetValueOrDefault(id)?.TypeId)));

            page.BindLookup(units);
            page.BindLookup(unitTypes);
            page.Bind(additional.SelectMany(group => group.Select(assignment =>
            {
                var unit = units.GetValueOrDefault(assignment.EquipmentId);
                var typeName = unit is null ? null : unitTypes.GetValueOrDefault(unit.TypeId)?.Name;
                return new AssignedUnitRow(assignment.Id, assignment.LoadId, assignment.EquipmentId, typeName);
            })));
        });
    }

    static IEnumerable<string> OptionalKey(string? key) => key is null ? [] : [key];

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var assignedUnits = loads.Children<AssignedUnitRow>(a => a.LoadId);
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
        var stops = loads.Children<VisitRow>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<DispatchNote>(n => n.LoadId);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carrier, c => c.Name)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Field(d => d.CustomerReference, customer, c => c.ExternalReference)
            .Field(d => d.AccountManagerName, manager, m => m.Name)
            .Field(d => d.EquipmentType, types, t => t.Name)
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profile, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, stops, s => s.FacilityName);
            })
            .Collection(d => d.Shipments, shipments, s => s.Id, i => i.Id,
                child => child.Field(i => i.Name, shipments, s => s.Name))
            .Collection(d => d.Events, events, e => e.Id, i => i.Id,
                child => child.Field(i => i.Name, events, e => e.Name))
            .Collection(d => d.Notes, notes, n => n.Id, i => i.Id,
                child => child.Field(i => i.Name, notes, n => n.Name))
            .Collection(d => d.AdditionalEquipment, assignedUnits, a => a.Id, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, assignedUnits, a => a.EquipmentId);
                child.Field(i => i.TypeName, assignedUnits, a => a.TypeName);
            })
            .BuildRelation(new("WideLoadSearch"));
    }
}


sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);
sealed record AssignedUnitRow(string Id, string LoadId, string EquipmentId, string? TypeName);


public abstract class Materialized<TDocument>(NpgsqlConnection sql, IMongoDatabase db, int size) where TDocument : class
{
    protected PostgresRootedView<Load, TDocument> view = null!;
    protected Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
        => async (ids, take, ct) => (await db.GetCollection<T>(collection)
            .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

    protected PostgresRootedTables<Load> Tables() =>
        PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 32 * Math.Max(size, 100), ConcurrentReads: 4))
            .GroupDependenciesByRoot()
            .UseSourceLookups();

    public Task InitializeAsync() => view.InitializeAsync();
    public Task<TDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task BackfillAsync() => view.BackfillAsync();

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        return view.ApplyAsync(before, after);
    }
}
