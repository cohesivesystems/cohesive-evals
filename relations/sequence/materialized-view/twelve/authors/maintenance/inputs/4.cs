using System.Linq.Expressions;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    static readonly RootedRelation<Document> Plan = Build();
    readonly NpgsqlConnection connection;
    readonly PostgresRootedView<Load, Document> view;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size,
        NpgsqlDataSource operators)
    {
        connection = sql;
        // Each root can have four child-owner keys and six scalar lookup keys.
        // Facility dependencies are bounded by the number of Stops in the page.
        var dependencies = (int)Math.Min(int.MaxValue, 10L * size + 100);
        view = PostgresRootedView.For<Load>(sql, "loads", l => l.Id,
                new(Roots: size, SourceRows: 100, Dependencies: dependencies))
            .Table<Stop>("stops", s => s.LoadId)
            .Table<Shipment>("shipments", s => s.LoadId)
            .Table<TrackingEvent>("tracking_events", e => e.LoadId)
            .Table<DispatchNote>("dispatch_notes", n => n.LoadId)
            .Table<Carrier>("carriers", c => c.Id)
            .Table<Customer>("customers", c => c.Id)
            .Table<Equipment>("equipment", e => e.Id)
            .Table<EquipmentType>("equipment_types", t => t.Id)
            .Bind(ReadById<Facility>(db, "facilities", f => f.Id))
            .Bind(ReadById<Preferences>(db, "preferences", p => p.Id))
            .Bind(ReadById<Profile>(db, "profiles", p => p.Id))
            .GroupDependenciesByRoot().Open(name, Plan, d => d.Id, operators);
    }

    static Func<IReadOnlyList<string>, int, CancellationToken, Task<T[]>> ReadById<T>(
        IMongoDatabase db, string name, Expression<Func<T, string>> id)
    {
        var collection = db.GetCollection<T>(name);
        return async (ids, take, ct) =>
        {
            if (ids.Count == 0)
                return [];

            var filter = Builders<T>.Filter.In(id, ids);
            return (await collection.Find(filter).Limit(take).ToListAsync(ct)).ToArray();
        };
    }

    static RootedRelation<Document> Build()
    {
        var loads = RelationQuery.Expression().Rooted<Load>(l => l.Id);
        var stops = loads.Children<Stop>(s => s.LoadId);
        var shipments = loads.Children<Shipment>(s => s.LoadId);
        var events = loads.Children<TrackingEvent>(e => e.LoadId);
        var notes = loads.Children<DispatchNote>(n => n.LoadId);
        var facilities = loads.Optional<Stop, Facility>(stops, s => s.FacilityId);
        var carriers = loads.Optional<Carrier>(l => l.CarrierId);
        var customers = loads.Optional<Customer>(l => l.CustomerId);
        var equipment = loads.Optional<Equipment>(l => l.EquipmentId);
        var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);
        var preferences = loads.Optional<Customer, Preferences>(customers, c => c.Id);
        var profiles = loads.Optional<Carrier, Profile>(carriers, c => c.Id);

        return loads.Project<Document>()
            .Identity(d => d.Id)
            .Field(d => d.Reference, loads.Root, l => l.Reference)
            .Field(d => d.CarrierName, carriers, c => c.Name)
            .Field(d => d.CustomerName, customers, c => c.Name)
            .Field(d => d.EquipmentType, types, t => t.Name)
            .Field(d => d.Preferences, preferences, p => p.Name)
            .Field(d => d.Profile, profiles, p => p.Name)
            .Collection(d => d.Stops, stops, s => s.Id, i => i.Id, child =>
            {
                child.Field(i => i.Sequence, stops, s => s.Sequence).OrderBy(i => i.Sequence);
                child.Field(i => i.FacilityName, facilities, f => f.Name);
            })
            .Collection(d => d.Shipments, shipments, s => s.Id, i => i.Id,
                child => child.Field(i => i.Name, shipments, s => s.Name))
            .Collection(d => d.Events, events, e => e.Id, i => i.Id,
                child => child.Field(i => i.Name, events, e => e.Name))
            .Collection(d => d.Notes, notes, n => n.Id, i => i.Id,
                child => child.Field(i => i.Name, notes, n => n.Name))
            .BuildRelation(new("LoadSearch"));
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<Document?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);

    public interface IChange
    {
        string Key { get; }
        Task Apply(PostgresRootedView<Load, Document> target, NpgsqlTransaction? transaction);
    }

    public sealed record Change<T>(string Key, T? Before, T? After) : IChange where T : class
    {
        public Task Apply(PostgresRootedView<Load, Document> target, NpgsqlTransaction? transaction)
        {
            if (transaction is null)
                return target.ApplyAsync(Before, After);
            return target.ApplyInTransactionAsync(transaction, Before, After);
        }
    }

    static IEnumerable<IChange> Pending(IReadOnlyList<IChange> changes)
    {
        return changes.Where(item => item is not Change<Profile> { After: null })
            .GroupBy(item => (item.GetType(), item.Key)).Select(group => group.Last());
    }

    async Task<bool> Claim(string id, NpgsqlTransaction? transaction)
    {
        const string insert = "insert into receipts(id) values($1) on conflict(id) do update set id=excluded.id";
        await using var command = new NpgsqlCommand(insert, connection, transaction);
        command.Parameters.AddWithValue(id);
        return await command.ExecuteNonQueryAsync() == 1;
    }

    public async Task PublishAsync(string deliveryId, IReadOnlyList<IChange> changes)
    {
        await using var transaction = await connection.BeginTransactionAsync();
        if (!await Claim(deliveryId, transaction))
            return;
        foreach (var change in Pending(changes))
            await change.Apply(view, transaction);
        await transaction.CommitAsync();
    }
}
