using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    static readonly RootedRelation<Document> Plan = Build();
    readonly PostgresRootedView<Load, Document> view;

    sealed record VisitInput(string Id, string LoadId, int Sequence, string? FacilityName);
    sealed record AssignmentInput(string Id, string LoadId, string EquipmentId, string? TypeName);
    sealed record NoteInput(string Id, string LoadId, string Name);

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Read<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        // Beyond the fixed keys per root, stops and assignments can request two keys
        // each, and shipments request their notes by shipment ID.
        const int sourceRows = 100;
        var dependencies = (int)Math.Min(int.MaxValue, 12L * size + 5L * sourceRows);
        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: sourceRows, Dependencies: dependencies))
            .GroupDependenciesByRoot();
        BindInputs(tables.Compose("shipment-notes-v1"), Read<Facility>("facilities"),
            Read<Preferences>("preferences"), Read<Profile>("profiles"));
        view = tables.Open(name, Plan, d => d.Id, operators);
    }

    static void BindInputs(
        PostgresRootedTables<Load>.PagePlan inputs,
        Func<IReadOnlyList<string>, int, CancellationToken, Task<Facility[]>> readFacilities,
        Func<IReadOnlyList<string>, int, CancellationToken, Task<Preferences[]>> readPreferences,
        Func<IReadOnlyList<string>, int, CancellationToken, Task<Profile[]>> readProfiles)
    {
        var carriers = inputs.Table<Carrier>("carriers", c => c.Id);
        var customers = inputs.Table<Customer>("customers", c => c.Id);
        var managers = inputs.Table<AccountManager>("account_managers", m => m.Id);
        var equipment = inputs.Table<Equipment>("equipment", e => e.Id);
        var types = inputs.Table<EquipmentType>("equipment_types", t => t.Id);
        var assignments = inputs.Table<EquipmentAssignment>("equipment_assignments", a => a.LoadId);
        var stops = inputs.Table<Stop>("stops", s => s.LoadId, s => s.Cancelled);
        var shipments = inputs.Table<Shipment>("shipments", s => s.LoadId);
        var events = inputs.Table<TrackingEvent>("tracking_events", e => e.LoadId);
        var notes = inputs.Table<DispatchNote>("dispatch_notes", n => n.ShipmentId);
        var facilities = inputs.External("facilities", (Facility f) => f.Id, readFacilities);
        var preferences = inputs.External("preferences", (Preferences p) => p.Id, readPreferences);
        var profiles = inputs.External("profiles", (Profile p) => p.Id, readProfiles);
        var aliases = inputs.Pairs<FacilityAlias>("facility_aliases", a => a.CustomerId, a => a.FacilityId);

        inputs.Read(async page =>
        {
            var carrierRows = await page.Lookup(carriers, l => Key(l.CarrierId));
            var customerRows = await page.Lookup(customers, l => Key(l.CustomerId));
            var assignmentRows = await page.Children(assignments, l => [l.Id]);
            IEnumerable<string> EquipmentKeys(Load load) =>
                Key(load.EquipmentId).Concat(assignmentRows[load.Id].Select(a => a.EquipmentId));

            var equipmentRows = await page.Lookup(equipment, EquipmentKeys);
            var typeRows = await page.Lookup(types, l => EquipmentKeys(l)
                .SelectMany(id => Key(Find(equipmentRows, id)?.TypeId)));
            Customer? CustomerFor(Load load) => Find(customerRows, load.CustomerId);

            page.Bind(carrierRows.Values);
            page.Bind(customerRows.Values);
            page.Bind(equipmentRows.Values);
            page.Bind((await page.Lookup(managers, l => Key(CustomerFor(l)?.ManagerId))).Values);
            page.Bind(typeRows.Values);
            page.Bind(from load in page.Roots
                      from assignment in assignmentRows[load.Id]
                      let typeId = Find(equipmentRows, assignment.EquipmentId)?.TypeId
                      select new AssignmentInput(assignment.Id, assignment.LoadId,
                          assignment.EquipmentId, Find(typeRows, typeId)?.Name));
            page.Bind((await page.Lookup(preferences, l => Key(CustomerFor(l)?.Id))).Values);
            page.Bind((await page.Lookup(profiles, l => Key(Find(carrierRows, l.CarrierId)?.Id))).Values);
            var shipmentRows = await page.Children(shipments, l => [l.Id]);
            page.Bind(shipmentRows.SelectMany(group => group));
            page.Bind((await page.Children(events, l => [l.Id])).SelectMany(group => group));
            var noteRows = await page.Children(notes, l => shipmentRows[l.Id].Select(s => s.Id));
            page.Bind(from load in page.Roots
                      from shipment in shipmentRows[load.Id]
                      from note in noteRows[shipment.Id]
                      select new NoteInput(note.Id, load.Id, note.Name));

            var stopRows = await page.Children(stops, l => [l.Id]);
            var facilityRows = await page.Lookup(facilities, l => stopRows[l.Id].Select(s => s.FacilityId));
            // Lookup tracks each eligible pair even when the alias has yet to be created.
            var aliasRows = await page.Lookup(aliases, l => CustomerFor(l) is { } customer
                ? stopRows[l.Id].Where(s => facilityRows.ContainsKey(s.FacilityId))
                    .Select(s => (customer.Id, s.FacilityId))
                : []);

            page.Bind(from load in page.Roots
                      let customer = CustomerFor(load)
                      from stop in stopRows[load.Id]
                      let facility = facilityRows.GetValueOrDefault(stop.FacilityId)
                      let alias = customer is null || facility is null
                          ? null
                          : aliasRows.GetValueOrDefault((customer.Id, facility.Id))
                      select new VisitInput(stop.Id, load.Id, stop.Sequence, alias?.Name ?? facility?.Name));
        });
    }

    static IEnumerable<string> Key(string? id) => id is null ? [] : [id];

    static T? Find<T>(Dictionary<string, T> rows, string? id) where T : class
        => id is null ? null : rows.GetValueOrDefault(id);

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var assignments = loads.Children<AssignmentInput>(a => a.LoadId);
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
        var stops = loads.Children<VisitInput>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<NoteInput>(n => n.LoadId);
        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carrier, c => c.Name)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Field(d => d.CustomerReference, customer, c => c.ExternalReference)
            .Field(d => d.AccountManagerName, manager, m => m.Name)
            .Field(d => d.EquipmentType, types, t => t.Name)
            .Collection(d => d.AdditionalEquipment, assignments, a => a.Id, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, assignments, a => a.EquipmentId);
                child.Field(i => i.TypeName, assignments, a => a.TypeName);
            })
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
            .BuildRelation(new("WideLoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);
}

public sealed class RouteSearch
{
    static readonly RootedRelation<RouteDocument> Plan = Build();
    readonly PostgresRootedView<Load, RouteDocument> view;

    sealed record VisitInput(string Id, string LoadId, int Sequence, string? FacilityName);

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        const int sourceRows = 100;
        var dependencies = (int)Math.Min(int.MaxValue, 4L * size + 2L * sourceRows);
        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: sourceRows, Dependencies: dependencies))
            .GroupDependenciesByRoot();

        var inputs = tables.Compose("route-v1");
        var customers = inputs.Table<Customer>("customers", c => c.Id);
        var stops = inputs.Table<Stop>("stops", s => s.LoadId, s => s.Cancelled);
        var facilities = inputs.External<Facility>("facilities", f => f.Id, async (ids, take, ct) =>
            (await db.GetCollection<Facility>("facilities")
                .Find(Builders<Facility>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray());
        var aliases = inputs.Pairs<FacilityAlias>("facility_aliases", a => a.CustomerId, a => a.FacilityId);

        inputs.Read(async page =>
        {
            var customerRows = await page.Lookup(customers, l => l.CustomerId is { } id ? [id] : []);
            Customer? CustomerFor(Load load) => load.CustomerId is { } id
                ? customerRows.GetValueOrDefault(id)
                : null;

            var stopRows = await page.Children(stops, l => [l.Id]);
            var facilityRows = await page.Lookup(facilities, l => stopRows[l.Id].Select(s => s.FacilityId));
            var aliasRows = await page.Lookup(aliases, l => CustomerFor(l) is { } customer
                ? stopRows[l.Id].Where(s => facilityRows.ContainsKey(s.FacilityId))
                    .Select(s => (customer.Id, s.FacilityId))
                : []);

            page.Bind(customerRows.Values);
            page.Bind(from load in page.Roots
                      let customer = CustomerFor(load)
                      from stop in stopRows[load.Id]
                      let facility = facilityRows.GetValueOrDefault(stop.FacilityId)
                      let alias = customer is null || facility is null
                          ? null
                          : aliasRows.GetValueOrDefault((customer.Id, facility.Id))
                      select new VisitInput(stop.Id, load.Id, stop.Sequence, alias?.Name ?? facility?.Name));
        });

        view = tables.Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<RouteDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var stops = loads.Children<VisitInput>(s => s.LoadId);
        return loads.Project<RouteDocument>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, stops, s => s.FacilityName);
            })
            .BuildRelation(new("RouteSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class
        => view.HandlesChange<T>() ? view.ApplyAsync(before, after) : Task.CompletedTask;
}
