using System.Linq.Expressions;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceLimit = 100;
    const string CarrierOwners =
        "select id from loads where carrier_id=$1 and id>$2 order by id limit $3";
    const string CustomerOwners =
        "select id from loads where customer_id=$1 and id>$2 order by id limit $3";
    const string EquipmentOwners =
        "select id from loads where equipment_id=$1 and id>$2 order by id limit $3";
    const string EquipmentTypeOwners = """
        select l.id from equipment e join loads l on l.equipment_id=e.id
        where e.type_id=$1 and l.id>$2 order by l.id limit $3
        """;
    const string FacilityOwners = """
        select distinct s.load_id from stops s join loads l on l.id=s.load_id
        where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
        """;
    const string PreferencesOwners = """
        select id from loads where customer_id=$1 and id>$2
        and exists (select 1 from customers where id=$1) order by id limit $3
        """;
    const string ProfileOwners = """
        select id from loads where carrier_id=$1 and id>$2
        and exists (select 1 from carriers where id=$1) order by id limit $3
        """;

    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoCollection<Facility> facilities;
    readonly IMongoCollection<Preferences> preferences;
    readonly IMongoCollection<Profile> profiles;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size,
        NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        facilities = db.GetCollection<Facility>("facilities");
        preferences = db.GetCollection<Preferences>("preferences");
        profiles = db.GetCollection<Profile>("profiles");
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    async Task Execute(string text, params object[] values)
    {
        await using var command = Command(text, values);
        await command.ExecuteNonQueryAsync();
    }

    public Task InitializeAsync() => Execute("""
        CREATE TABLE IF NOT EXISTS builds(
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, last_root text);
        CREATE UNIQUE INDEX IF NOT EXISTS build_state ON builds(name,(last_root IS NULL));
        CREATE TABLE IF NOT EXISTS documents(
            scope uuid REFERENCES builds(id) ON DELETE CASCADE, root text, body jsonb NOT NULL,
            PRIMARY KEY(scope,root));
        """);

    async Task<Guid> Published()
    {
        await using var command = Command("SELECT id FROM builds WHERE name=$1 AND last_root IS NULL", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id
            : throw new InvalidOperationException("No published view.");
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            SELECT d.body FROM builds b LEFT JOIN documents d ON d.scope=b.id AND d.root=$2
            WHERE b.name=$1 AND b.last_root IS NULL
            """, name, id);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return row.IsDBNull(0) ? null : JsonSerializer.Deserialize<Document>(row.GetString(0));
    }

    async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    public async Task BackfillAsync()
    {
        // A null cursor denotes publication. Empty text precedes every legal root ID.
        Guid scope;
        string cursor;
        await using (var start = Command("""
            INSERT INTO builds(name,last_root) VALUES($1,'')
            ON CONFLICT(name,(last_root IS NULL)) DO UPDATE SET name=excluded.name
            RETURNING id,last_root
            """, name))
        await using (var row = await start.ExecuteReaderAsync())
        {
            await row.ReadAsync();
            scope = row.GetGuid(0);
            cursor = row.GetString(1);
        }

        while (true)
        {
            var ids = await Keys("SELECT id FROM loads WHERE id>$1 ORDER BY id LIMIT $2", cursor, size);
            if (ids.Length == 0)
                break;

            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids);
            await Execute("UPDATE builds SET last_root=$2 WHERE id=$1", scope, ids[^1]);
            await page.CommitAsync();
            cursor = ids[^1];
        }

        await using var publish = await sql.BeginTransactionAsync();
        await Execute("DELETE FROM builds WHERE name=$1 AND last_root IS NULL", name);
        await Execute("UPDATE builds SET last_root=NULL WHERE id=$1", scope);
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        object?[] images = [before, after];
        switch (after ?? before)
        {
            case Load:
                await RefreshRoots(scope, ChangedKeys<Load>(images, load => load.Id));
                break;
            case Stop:
                await RefreshRoots(scope, ChangedKeys<Stop>(images, stop => stop.LoadId));
                break;
            case Shipment:
                await RefreshRoots(scope, ChangedKeys<Shipment>(images, shipment => shipment.LoadId));
                break;
            case TrackingEvent:
                await RefreshRoots(scope, ChangedKeys<TrackingEvent>(images, trackingEvent => trackingEvent.LoadId));
                break;
            case DispatchNote:
                await RefreshRoots(scope, ChangedKeys<DispatchNote>(images, note => note.LoadId));
                break;
            case Facility:
                await RefreshOwners(scope, ChangedKeys<Facility>(images, facility => facility.Id), FacilityOwners);
                break;
            case Carrier:
                await RefreshOwners(scope, ChangedKeys<Carrier>(images, carrier => carrier.Id), CarrierOwners);
                break;
            case Customer:
                await RefreshOwners(scope, ChangedKeys<Customer>(images, customer => customer.Id), CustomerOwners);
                break;
            case Equipment:
                await RefreshOwners(scope, ChangedKeys<Equipment>(images, equipment => equipment.Id), EquipmentOwners);
                break;
            case EquipmentType:
                await RefreshOwners(scope, ChangedKeys<EquipmentType>(images, type => type.Id), EquipmentTypeOwners);
                break;
            case Preferences:
                await RefreshOwners(scope, ChangedKeys<Preferences>(images, preference => preference.Id), PreferencesOwners);
                break;
            case Profile:
                await RefreshOwners(scope, ChangedKeys<Profile>(images, profile => profile.Id), ProfileOwners);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    static string[] ChangedKeys<T>(object?[] images, Func<T, string> selectKey) =>
        images.OfType<T>().Select(selectKey).Distinct(StringComparer.Ordinal).ToArray();

    async Task RefreshRoots(Guid scope, string[] ids)
    {
        foreach (var batch in ids.Chunk(size))
            await Replace(scope, batch);
    }

    async Task RefreshOwners(Guid scope, string[] keys, string query)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, keys[0], cursor, size);
            if (keys.Length == 2)
            {
                // Page both relationships from the same cursor so a shared owner is refreshed once.
                var otherIds = await Keys(query, keys[1], cursor, size);
                ids = ids.Union(otherIds, StringComparer.Ordinal)
                    .Order(StringComparer.Ordinal).Take(size).ToArray();
            }

            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    sealed record Root(string Id, string Reference, string? CarrierId, string? CarrierName,
        string? CustomerId, string? CustomerName, string? EquipmentType);

    async Task<List<Root>> ReadRoots(string[] ids)
    {
        await using var command = Command("""
            SELECT l.id,l.reference,c.id,c.name,u.id,u.name,t.name
            FROM loads l
            LEFT JOIN carriers c ON c.id=l.carrier_id
            LEFT JOIN customers u ON u.id=l.customer_id
            LEFT JOIN equipment e ON e.id=l.equipment_id
            LEFT JOIN equipment_types t ON t.id=e.type_id
            WHERE l.id=ANY($1)
            """, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        List<Root> roots = [];
        while (await rows.ReadAsync())
        {
            roots.Add(new(rows.GetString(0), rows.GetString(1), OptionalText(rows, 2),
                OptionalText(rows, 3), OptionalText(rows, 4), OptionalText(rows, 5), OptionalText(rows, 6)));
        }
        return roots;
    }

    static string? OptionalText(NpgsqlDataReader row, int column) =>
        row.IsDBNull(column) ? null : row.GetString(column);

    async Task<List<T>> ReadChildren<T>(string query, string[] owners, string source,
        Func<NpgsqlDataReader, T> map)
    {
        await using var command = Command(query, (object)owners);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> children = [];
        while (await rows.ReadAsync())
        {
            if (children.Count == SourceLimit)
                throw new InvalidOperationException($"{source} page exceeds the source row limit.");
            children.Add(map(rows));
        }
        return children;
    }

    async Task<ILookup<string, Item>> ReadItems(string query, string[] owners, string source)
    {
        var items = await ReadChildren(query, owners, source,
            row => (Owner: row.GetString(1), Item: new Item(row.GetString(0), row.GetString(2))));
        return items.OrderBy(child => child.Item.Id, StringComparer.Ordinal)
            .ToLookup(child => child.Owner, child => child.Item, StringComparer.Ordinal);
    }

    static async Task<Dictionary<string, string>> ReadNames<T>(IMongoCollection<T> collection,
        IEnumerable<string?> requested, Expression<Func<T, string>> id, Func<T, string> readName)
    {
        var keys = requested.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();
        if (keys.Length == 0)
            return [];

        var matches = await collection.Find(Builders<T>.Filter.In(id, keys))
            .Limit(SourceLimit + 1).ToListAsync();
        if (matches.Count > SourceLimit)
            throw new InvalidOperationException("MongoDB page exceeds the source row limit.");
        return matches.ToDictionary(id.Compile(), readName, StringComparer.Ordinal);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var roots = await ReadRoots(ids);
        if (roots.Count == 0)
        {
            await DeleteDocuments(scope, ids);
            return;
        }

        var owners = roots.Select(root => root.Id).ToArray();
        var stops = await ReadChildren("""
            SELECT id,load_id,sequence,facility_id FROM stops WHERE load_id=ANY($1)
            ORDER BY sequence,id LIMIT 101
            """, owners, "Stop",
            row => new Stop(row.GetString(0), row.GetString(1), row.GetInt32(2), row.GetString(3)));
        var shipments = await ReadItems("""
            SELECT id,load_id,name FROM shipments WHERE load_id=ANY($1) LIMIT 101
            """, owners, "Shipment");
        var events = await ReadItems("""
            SELECT id,load_id,name FROM tracking_events WHERE load_id=ANY($1) LIMIT 101
            """, owners, "Tracking event");
        var notes = await ReadItems("""
            SELECT id,load_id,name FROM dispatch_notes WHERE load_id=ANY($1) LIMIT 101
            """, owners, "Dispatch note");

        var facilityNames = await ReadNames(facilities, stops.Select(stop => stop.FacilityId),
            facility => facility.Id, facility => facility.Name);
        var preferenceNames = await ReadNames(preferences, roots.Select(root => root.CustomerId),
            preference => preference.Id, preference => preference.Name);
        var profileNames = await ReadNames(profiles, roots.Select(root => root.CarrierId),
            profile => profile.Id, profile => profile.Name);

        var visits = stops.ToLookup(stop => stop.LoadId,
            stop => new Visit(stop.Id, stop.Sequence, facilityNames.GetValueOrDefault(stop.FacilityId)),
            StringComparer.Ordinal);
        var documents = roots.Select(root => new Document(root.Id, root.Reference, root.CarrierName,
            root.CustomerName, root.EquipmentType,
            root.CustomerId is null ? null : preferenceNames.GetValueOrDefault(root.CustomerId),
            root.CarrierId is null ? null : profileNames.GetValueOrDefault(root.CarrierId),
            visits[root.Id].ToArray(), shipments[root.Id].ToArray(), events[root.Id].ToArray(),
            notes[root.Id].ToArray()));

        await DeleteDocuments(scope, ids);
        await Execute("""
            INSERT INTO documents (scope,root,body)
            SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) AS rows(doc)
            """, scope, JsonSerializer.Serialize(documents));
    }

    Task DeleteDocuments(Guid scope, string[] ids) =>
        Execute("DELETE FROM documents WHERE scope=$1 AND root=ANY($2)", scope, ids);
}
