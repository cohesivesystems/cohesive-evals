using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;
using System.Linq.Expressions;
using System.Text.Json;
using System.Text.Json.Serialization;

public sealed class Search : ISearch
{
    static readonly RootedRelation<ProjectedDocument> Plan = Build();
    readonly PostgresRootedView<Load, ProjectedDocument> view;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size,
        NpgsqlDataSource operators)
    {
        const int sourceRows = 100;
        // Four child lookups, three direct references and three chained references per Load,
        // plus a Facility lookup per Stop.
        var dependencies = (int)Math.Min(int.MaxValue, 10L * size + sourceRows);
        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: sourceRows, Dependencies: dependencies,
                    ExecutionRows: Math.Max(100_000, size)))
            .Table<Stop>("stops", s => s.LoadId)
            .Bind(ChildLookup(sql, "shipments", (id, data) => new ChildGroup<Shipment>(id, data)))
            .Bind(ChildLookup(sql, "tracking_events", (id, data) => new ChildGroup<TrackingEvent>(id, data)))
            .Bind(ChildLookup(sql, "dispatch_notes", (id, data) => new ChildGroup<DispatchNote>(id, data)))
            .Table<Carrier>("carriers", c => c.Id)
            .Table<Customer>("customers", c => c.Id)
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
            .Bind(MongoLookup<Facility>(db, "facilities", f => f.Id))
            .Bind(MongoLookup<Preferences>(db, "preferences", p => p.Id))
            .Bind(MongoLookup<Profile>(db, "profiles", p => p.Id))
            .Open(name, Plan, d => d.Id, operators);
    }

    // Return one row per owner so the relation's flat evaluation does not multiply sibling items.
    // Apply the source row limit before grouping.
    static Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> ChildLookup<T>(
        NpgsqlConnection sql, string tableName, Func<string, string, T> group)
    {
        return async (ids, take, ct) =>
        {
            await using var command = sql.CreateCommand();
            command.CommandText = $"""select "id","load_id","name" from "public"."{tableName}" where "load_id"=any($1) limit $2""";
            command.Parameters.AddWithValue(ids.ToArray());
            command.Parameters.AddWithValue(take);

            var itemsByOwner = new Dictionary<string, List<Item>>(StringComparer.Ordinal);
            await using var rows = await command.ExecuteReaderAsync(ct);
            var count = 0;
            while (await rows.ReadAsync(ct))
            {
                if (++count == take)
                    throw new InvalidOperationException($"The {tableName} lookup exceeded its source row limit.");

                var owner = rows.GetString(1);
                if (!itemsByOwner.TryGetValue(owner, out var items))
                {
                    items = [];
                    itemsByOwner.Add(owner, items);
                }
                items.Add(new Item(rows.GetString(0), rows.GetString(2)));
            }

            return itemsByOwner.Select(entry => group(entry.Key,
                JsonSerializer.Serialize(entry.Value.OrderBy(item => item.Id, StringComparer.Ordinal)))).ToArray();
        };
    }

    static Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> MongoLookup<T>(
        IMongoDatabase db, string collectionName, Expression<Func<T, string>> id)
    {
        var collection = db.GetCollection<T>(collectionName);
        return async (ids, take, ct) =>
            (await collection.Find(Builders<T>.Filter.In(id, ids)).Limit(take).ToListAsync(ct)).ToArray();
    }

    static RootedRelation<ProjectedDocument> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
        var shipments = loads.Optional<ChildGroup<Shipment>>(l => l.Id);
        var events = loads.Optional<ChildGroup<TrackingEvent>>(l => l.Id);
        var notes = loads.Optional<ChildGroup<DispatchNote>>(l => l.Id);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var carriers = loads.Optional<Carrier>(l => l.CarrierId);
        var customers = loads.Optional<Customer>(l => l.CustomerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var preferences = loads.Optional<Customer, Preferences>(customers, c => c.Id);
        var profiles = loads.Optional<Carrier, Profile>(carriers, c => c.Id);
        return loads.Project<ProjectedDocument>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carriers, c => c.Name)
            .Field(d => d.CustomerName, customers, c => c.Name)
            .Field(d => d.EquipmentType, types, t => t.Name)
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profiles, p => p.Name)
            .Field(d => d.ShipmentData, shipments, s => s.Data)
            .Field(d => d.EventData, events, e => e.Data)
            .Field(d => d.NoteData, notes, n => n.Data)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, facilities, f => f.Name);
            })
            .BuildRelation(new("LoadSearch"));
    }

    sealed record ChildGroup<T>(string Id, string? Data);

    [JsonConverter(typeof(ProjectedDocumentConverter))]
    sealed record ProjectedDocument(string Id, string Reference, string? CarrierName, string? CustomerName,
        string? EquipmentType, string? Preferences, string? Profile, IReadOnlyList<Visit> Stops,
        string? ShipmentData, string? EventData, string? NoteData)
    {
        internal Document? Published { get; init; }

        public Document ToDocument() => Published ?? new(Id, Reference, CarrierName, CustomerName,
            EquipmentType, Preferences, Profile, Stops, Items(ShipmentData), Items(EventData), Items(NoteData));

        static Item[] Items(string? data) => data is null ? [] : JsonSerializer.Deserialize<Item[]>(data)!;
    }

    // Relation assembly reads packed groups. The store reads and writes the public Document shape.
    sealed class ProjectedDocumentConverter : JsonConverter<ProjectedDocument>
    {
        public override ProjectedDocument? Read(ref Utf8JsonReader reader, Type type, JsonSerializerOptions options)
        {
            using var payload = JsonDocument.ParseValue(ref reader);
            var root = payload.RootElement;
            var document = root.Deserialize<Document>(options);
            if (document is null)
                return null;

            var projected = new ProjectedDocument(document.Id, document.Reference, document.CarrierName,
                document.CustomerName, document.EquipmentType, document.Preferences, document.Profile, document.Stops,
                null, null, null);
            return root.TryGetProperty(nameof(ProjectedDocument.ShipmentData), out var shipments)
                ? projected with
                {
                    ShipmentData = shipments.GetString(),
                    EventData = root.GetProperty(nameof(ProjectedDocument.EventData)).GetString(),
                    NoteData = root.GetProperty(nameof(ProjectedDocument.NoteData)).GetString()
                }
                : projected with { Published = document };
        }

        public override void Write(Utf8JsonWriter writer, ProjectedDocument value, JsonSerializerOptions options) =>
            JsonSerializer.Serialize(writer, value.ToDocument(), options);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public async Task<Document?> GetAsync(string id) => (await view.GetAsync(id))?.ToDocument();

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (typeof(T) == typeof(Shipment))
            return ApplyChild(before as Shipment, after as Shipment, s => s.LoadId);
        if (typeof(T) == typeof(TrackingEvent))
            return ApplyChild(before as TrackingEvent, after as TrackingEvent, e => e.LoadId);
        if (typeof(T) == typeof(DispatchNote))
            return ApplyChild(before as DispatchNote, after as DispatchNote, n => n.LoadId);
        return view.ApplyAsync(before, after);
    }

    Task ApplyChild<T>(T? before, T? after, Func<T, string> owner) where T : class =>
        view.ApplyAsync(before is null ? null : new ChildGroup<T>(owner(before), null),
            after is null ? null : new ChildGroup<T>(owner(after), null));
}
