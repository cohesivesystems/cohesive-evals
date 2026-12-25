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
        view = tables.Open(name, Plan, d => d.Id, operators);
    }


    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var additionalEquipment = loads.Children<AssignedEquipmentRow>(a => a.LoadId);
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
            .Collection(d => d.AdditionalEquipment, additionalEquipment, a => a.Id, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, additionalEquipment, a => a.EquipmentId);
                child.Field(i => i.TypeName, additionalEquipment, a => a.TypeName);
            })
            .BuildRelation(new("WideLoadSearch"));
    }
}


sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);
sealed record AssignedEquipmentRow(string Id, string LoadId, string EquipmentId, string? TypeName);


public abstract class Materialized<TDocument>(NpgsqlConnection sql, IMongoDatabase db, int size) where TDocument : class
{
    protected PostgresRootedView<Load, TDocument> view = null!;
    protected Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
        => async (ids, take, ct) => (await db.GetCollection<T>(collection)
            .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

    protected PostgresRootedTables<Load> Tables()
    {
        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 32 * Math.Max(size, 100), ConcurrentReads: 4))
            .GroupDependenciesByRoot().UseSourceLookups();

        var inputs = tables.Compose("visits-equipment-v1");
        var customers = inputs.Table<Customer>("customers", c => c.Id);
        var stops = inputs.Table<Stop>("stops", s => s.LoadId);
        var facilities = inputs.External<Facility>("facilities", f => f.Id, Mongo<Facility>("facilities"));
        var aliases = inputs.Pairs<FacilityAlias>("facility_aliases", a => a.CustomerId, a => a.FacilityId);
        var assignments = inputs.Table<EquipmentAssignment>("equipment_assignments", a => a.LoadId);
        var equipment = inputs.Table<Equipment>("equipment", e => e.Id);
        var types = inputs.Table<EquipmentType>("equipment_types", t => t.Id);

        inputs.Read(async page =>
        {
            var buyers = await page.Lookup(customers, l => OptionalKey(l.CustomerId));
            var visits = await page.Children(stops, l => [l.Id]);
            var sites = await page.Lookup(facilities, l => visits[l.Id].Select(s => s.FacilityId));

            IEnumerable<(string CustomerId, string FacilityId)> AliasKeys(Load load)
            {
                if (load.CustomerId is not { } customerId || !buyers.ContainsKey(customerId))
                    return [];

                return visits[load.Id].Where(s => sites.ContainsKey(s.FacilityId))
                    .Select(s => (customerId, s.FacilityId));
            }

            var names = await page.Lookup(aliases, AliasKeys);
            page.Bind(buyers.Values);
            page.Bind(page.Roots.SelectMany(load => visits[load.Id].Select(stop =>
            {
                var site = sites.GetValueOrDefault(stop.FacilityId);
                var alias = load.CustomerId is { } customerId && site is not null
                    ? names.GetValueOrDefault((customerId, site.Id))
                    : null;
                return new VisitRow(stop.Id, stop.LoadId, stop.Sequence, alias?.Name ?? site?.Name);
            })));

            var links = await page.Children(assignments, l => [l.Id]);
            IEnumerable<string> EquipmentKeys(Load load) =>
                OptionalKey(load.EquipmentId).Concat(links[load.Id].Select(a => a.EquipmentId));

            var units = await page.Lookup(equipment, EquipmentKeys);
            string? TypeId(string equipmentId) => units.GetValueOrDefault(equipmentId)?.TypeId;

            var unitTypes = await page.Lookup(types, l => EquipmentKeys(l).Select(TypeId).OfType<string>());
            page.Bind(units.Values);
            page.Bind(unitTypes.Values);
            page.Bind(links.SelectMany(group => group.Select(assignment => new AssignedEquipmentRow(
                assignment.Id, assignment.LoadId, assignment.EquipmentId,
                TypeId(assignment.EquipmentId) is { } typeId ? unitTypes.GetValueOrDefault(typeId)?.Name : null))));
        });

        return tables;
    }

    static IEnumerable<string> OptionalKey(string? key) => key is null ? [] : [key];

    public Task InitializeAsync() => view.InitializeAsync();
    public Task<TDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task BackfillAsync() => view.BackfillAsync();

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        return view.ApplyAsync(before, after);
    }
}
