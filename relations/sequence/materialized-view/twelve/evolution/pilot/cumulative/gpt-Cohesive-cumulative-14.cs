using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    static readonly RootedRelation<Document> Plan = Build();
    readonly PostgresRootedView<Load, Document> view;

    sealed record NamedStop(string Id, string LoadId, int Sequence, string? FacilityName);
    sealed record NamedAssignment(string Id, string LoadId, string EquipmentId, string? TypeName);
    sealed record LoadNote(string Id, string LoadId, string Name);

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> Mongo<T>(string collection)
            => async (ids, take, ct) => (await db.GetCollection<T>(collection)
                .Find(Builders<T>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray();

        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 16 * Math.Max(size, 100), ConcurrentReads: 4))
            .GroupDependenciesByRoot();
        var inputs = tables.Compose("shipment-notes-v1");
        var customers = inputs.Table<Customer>("customers", c => c.Id);
        var managers = inputs.Table<AccountManager>("account_managers", m => m.Id);
        var carriers = inputs.Table<Carrier>("carriers", c => c.Id);
        var equipment = inputs.Table<Equipment>("equipment", e => e.Id);
        var types = inputs.Table<EquipmentType>("equipment_types", t => t.Id);
        var assignments = inputs.Table<EquipmentAssignment>("equipment_assignments", a => a.LoadId);
        var preferences = inputs.External<Preferences>("preferences", p => p.Id, Mongo<Preferences>("preferences"));
        var profiles = inputs.External<Profile>("profiles", p => p.Id, Mongo<Profile>("profiles"));
        var stops = inputs.Table<Stop>("stops", s => s.LoadId, exclude: s => s.Cancelled);
        var facilities = inputs.External<Facility>("facilities", f => f.Id, Mongo<Facility>("facilities"));
        var aliases = inputs.Pairs<FacilityAlias>("facility_aliases", a => a.CustomerId, a => a.FacilityId);
        var shipments = inputs.Table<Shipment>("shipments", s => s.LoadId);
        var events = inputs.Table<TrackingEvent>("tracking_events", e => e.LoadId);
        var notes = inputs.Table<DispatchNote>("dispatch_notes", n => n.ShipmentId);

        inputs.Read(async page =>
        {
            var customerRows = await page.Lookup(customers, l => Key(l.CustomerId));
            var carrierRows = await page.Lookup(carriers, l => Key(l.CarrierId));
            var assignmentRows = await page.Children(assignments, l => [l.Id]);
            var equipmentRows = await page.Lookup(equipment, l =>
                Key(l.EquipmentId).Concat(assignmentRows[l.Id].Select(a => a.EquipmentId)));
            var typeRows = await page.Lookup(types, l =>
                Key(Match(equipmentRows, l.EquipmentId)?.TypeId).Concat(
                    assignmentRows[l.Id].SelectMany(a => Key(Match(equipmentRows, a.EquipmentId)?.TypeId))));
            page.BindLookup(customerRows);
            page.BindLookup(carrierRows);
            page.BindLookup(equipmentRows);
            page.BindLookup(await page.Lookup(managers, l => Key(Match(customerRows, l.CustomerId)?.ManagerId)));
            page.BindLookup(await page.Lookup(preferences, l => Key(Match(customerRows, l.CustomerId)?.Id)));
            page.BindLookup(await page.Lookup(profiles, l => Key(Match(carrierRows, l.CarrierId)?.Id)));
            page.BindLookup(typeRows);
            page.Bind(assignmentRows.SelectMany(group => group.Select(assignment =>
                new NamedAssignment(assignment.Id, assignment.LoadId, assignment.EquipmentId,
                    Match(typeRows, Match(equipmentRows, assignment.EquipmentId)?.TypeId)?.Name))));

            var stopRows = await page.Children(stops, l => [l.Id]);
            var facilityRows = await page.Lookup(facilities, l => stopRows[l.Id].Select(s => s.FacilityId));
            // Track every eligible pair, including pairs with no alias row yet.
            var aliasRows = await page.Lookup(aliases, l =>
                Match(customerRows, l.CustomerId) is { } customer
                    ? stopRows[l.Id].Where(s => facilityRows.ContainsKey(s.FacilityId))
                        .Select(s => (customer.Id, s.FacilityId))
                    : []);

            page.Bind(page.Roots.SelectMany(load =>
            {
                var customer = Match(customerRows, load.CustomerId);
                return stopRows[load.Id].Select(stop =>
                {
                    var facility = facilityRows.GetValueOrDefault(stop.FacilityId);
                    var alias = customer is not null && facility is not null
                        ? aliasRows.GetValueOrDefault((customer.Id, facility.Id))
                        : null;
                    return new NamedStop(stop.Id, stop.LoadId, stop.Sequence, alias?.Name ?? facility?.Name);
                });
            }));

            var shipmentRows = await page.Children(shipments, l => [l.Id]);
            var noteRows = await page.Children(notes, l => shipmentRows[l.Id].Select(s => s.Id));
            page.Bind(shipmentRows.SelectMany(group => group));
            page.Bind((await page.Children(events, l => [l.Id])).SelectMany(group => group));
            page.Bind(shipmentRows.SelectMany(group => group.SelectMany(shipment =>
                noteRows[shipment.Id].Select(note => new LoadNote(note.Id, shipment.LoadId, note.Name)))));
        });

        view = tables.Open(name, Plan, d => d.Id, operators);
    }

    static IEnumerable<string> Key(string? id) => id is null ? [] : [id];

    static T? Match<T>(IReadOnlyDictionary<string, T> rows, string? id) where T : class
        => id is null ? null : rows.GetValueOrDefault(id);

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var carrier = loads.Optional<Carrier>(l => l.CarrierId);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var manager = loads.Optional<Customer, AccountManager>(customer, c => c.ManagerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var preferences = loads.Optional<Customer, Preferences>(customer, c => c.Id);
        var profile = loads.Optional<Carrier, Profile>(carrier, c => c.Id);
        var stops = loads.Children<NamedStop>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<LoadNote>(n => n.LoadId);
        var assignments = loads.Children<NamedAssignment>(a => a.LoadId);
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
            .Collection(d => d.AdditionalEquipment, assignments, a => a.Id, i => i.AssignmentId, child =>
            {
                child.Field(i => i.EquipmentId, assignments, a => a.EquipmentId);
                child.Field(i => i.TypeName, assignments, a => a.TypeName);
            })
            .BuildRelation(new("WideLoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await view.ApplyAsync(before, after);
    }
}

public sealed class RouteSearch
{
    static readonly RootedRelation<RouteDocument> Plan = Build();
    readonly PostgresRootedView<Load, RouteDocument> view;

    sealed record NamedStop(string Id, string LoadId, int Sequence, string? FacilityName);

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        var tables = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: 16 * Math.Max(size, 100), ConcurrentReads: 4))
            .GroupDependenciesByRoot();
        var inputs = tables.Compose("route-search-v1");
        var customers = inputs.Table<Customer>("customers", c => c.Id);
        var stops = inputs.Table<Stop>("stops", s => s.LoadId, exclude: s => s.Cancelled);
        var facilities = inputs.External<Facility>("facilities", f => f.Id,
            async (ids, take, ct) => (await db.GetCollection<Facility>("facilities")
                .Find(Builders<Facility>.Filter.In("_id", ids)).Limit(take).ToListAsync(ct)).ToArray());
        var aliases = inputs.Pairs<FacilityAlias>("facility_aliases", a => a.CustomerId, a => a.FacilityId);

        inputs.Read(async page =>
        {
            var customerRows = await page.Lookup(customers, l => l.CustomerId is null ? [] : [l.CustomerId]);
            var stopRows = await page.Children(stops, l => [l.Id]);
            var facilityRows = await page.Lookup(facilities, l => stopRows[l.Id].Select(s => s.FacilityId));
            var aliasRows = await page.Lookup(aliases, l =>
                l.CustomerId is { } customerId && customerRows.ContainsKey(customerId)
                    ? stopRows[l.Id].Where(s => facilityRows.ContainsKey(s.FacilityId))
                        .Select(s => (customerId, s.FacilityId))
                    : []);

            page.BindLookup(customerRows);
            page.Bind(page.Roots.SelectMany(load => stopRows[load.Id].Select(stop =>
            {
                var facility = facilityRows.GetValueOrDefault(stop.FacilityId);
                var alias = load.CustomerId is { } customerId && facility is not null
                    ? aliasRows.GetValueOrDefault((customerId, facility.Id))
                    : null;
                return new NamedStop(stop.Id, stop.LoadId, stop.Sequence, alias?.Name ?? facility?.Name);
            })));
        });

        view = tables.Open(name, Plan, d => d.Id, operators);
    }

    static RootedRelation<RouteDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var customer = loads.Optional<Customer>(l => l.CustomerId);
        var stops = loads.Children<NamedStop>(s => s.LoadId);
        return loads.Project<RouteDocument>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CustomerName, customer, c => c.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, stops, s => s.FacilityName);
            })
            .BuildRelation(new("RouteLoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (view.HandlesChange<T>())
            await view.ApplyAsync(before, after);
    }
}


