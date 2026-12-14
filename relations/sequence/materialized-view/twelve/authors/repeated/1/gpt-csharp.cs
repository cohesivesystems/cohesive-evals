using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;

    readonly NpgsqlConnection sql;
    readonly NpgsqlDataSource operators;
    readonly string name;
    readonly int size;
    readonly IMongoCollection<Facility> facilities;
    readonly IMongoCollection<Preferences> preferences;
    readonly IMongoCollection<Profile> profiles;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size,
        NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.operators = operators;
        this.name = name;
        this.size = size;
        facilities = db.GetCollection<Facility>("facilities");
        preferences = db.GetCollection<Preferences>("preferences");
        profiles = db.GetCollection<Profile>("profiles");
    }

    static void Bind(NpgsqlCommand command, object[] values)
    {
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        Bind(command, values);
        return command;
    }

    async Task Write(string text, params object[] values)
    {
        await using var command = Command(text, values);
        await command.ExecuteNonQueryAsync();
    }

    public Task InitializeAsync() => Write("""
        create table if not exists builds(
            id uuid primary key, name text not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds(id) on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id
            : throw new InvalidOperationException("No published view.");
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = operators.CreateCommand("""
            select d.body from builds b
            left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """);
        Bind(command, [name, id]);
        var body = await command.ExecuteScalarAsync();
        return body switch
        {
            null => throw new InvalidOperationException("No published view."),
            DBNull => null,
            string json => JsonSerializer.Deserialize<Document>(json),
            _ => throw new InvalidOperationException("Unexpected document storage type.")
        };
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
        // An empty cursor precedes every source ID. A null cursor marks publication.
        await using var start = Command("""
            insert into builds(name,last_root,id) values($1,'',$2)
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name, Guid.NewGuid());
        Guid scope;
        string cursor;
        await using (var row = await start.ExecuteReaderAsync())
        {
            await row.ReadAsync();
            scope = row.GetGuid(0);
            cursor = row.GetString(1);
        }

        while (true)
        {
            var ids = await Keys("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
                break;

            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids);
            cursor = ids[^1];
            await Write("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await Write("delete from builds where name=$1 and last_root is null", name);
        await Write("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    const string CarrierOwners = "select id from loads where carrier_id=$1 and id>$2 order by id limit $3";
    const string CustomerOwners = "select id from loads where customer_id=$1 and id>$2 order by id limit $3";
    const string EquipmentOwners = "select id from loads where equipment_id=$1 and id>$2 order by id limit $3";

    const string FacilityOwners = """
        select distinct s.load_id from stops s join loads l on l.id=s.load_id
        where s.facility_id=$1 and s.load_id>$2
        order by s.load_id limit $3
        """;

    const string AdditionalFacilityOwners = """
        select distinct s.load_id from stops s join loads l on l.id=s.load_id
        where s.facility_id=$1 and s.load_id>$2 and not exists (
            select 1 from stops other where other.facility_id=$4 and other.load_id=s.load_id
        )
        order by s.load_id limit $3
        """;

    static IEnumerable<string> ChangedKeys<T>(T? before, T? after, Func<T, string> key) where T : class =>
        new[] { before, after }.OfType<T>().Select(key).Distinct(StringComparer.Ordinal);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (after ?? before)
        {
            case Load:
                await RefreshRoots(scope, ChangedKeys(before as Load, after as Load, row => row.Id));
                break;
            case Stop:
                await RefreshRoots(scope, ChangedKeys(before as Stop, after as Stop, row => row.LoadId));
                break;
            case Shipment:
                await RefreshRoots(scope, ChangedKeys(before as Shipment, after as Shipment, row => row.LoadId));
                break;
            case TrackingEvent:
                await RefreshRoots(scope,
                    ChangedKeys(before as TrackingEvent, after as TrackingEvent, row => row.LoadId));
                break;
            case DispatchNote:
                await RefreshRoots(scope,
                    ChangedKeys(before as DispatchNote, after as DispatchNote, row => row.LoadId));
                break;
            case Facility:
                var keys = ChangedKeys(before as Facility, after as Facility, row => row.Id).ToArray();
                await RefreshOwners(scope, [keys[0]], FacilityOwners);
                if (keys.Length == 2)
                    await RefreshOwners(scope, [keys[1]], AdditionalFacilityOwners, keys[0]);
                break;
            case Carrier:
                await RefreshOwners(scope, ChangedKeys(before as Carrier, after as Carrier, row => row.Id),
                    CarrierOwners);
                break;
            case Customer:
                await RefreshOwners(scope, ChangedKeys(before as Customer, after as Customer, row => row.Id),
                    CustomerOwners);
                break;
            case Equipment:
                await RefreshOwners(scope, ChangedKeys(before as Equipment, after as Equipment, row => row.Id),
                    EquipmentOwners);
                break;
            case EquipmentType:
                await RefreshOwners(scope,
                    ChangedKeys(before as EquipmentType, after as EquipmentType, row => row.Id), """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences:
                await RefreshOwners(scope,
                    ChangedKeys(before as Preferences, after as Preferences, row => row.Id), """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Profile:
                await RefreshOwners(scope, ChangedKeys(before as Profile, after as Profile, row => row.Id), """
                    select l.id from carriers c join loads l on l.carrier_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    async Task RefreshRoots(Guid scope, IEnumerable<string> ids)
    {
        foreach (var batch in ids.Chunk(size))
            await Replace(scope, batch);
    }

    async Task RefreshOwners(Guid scope, IEnumerable<string> keys, string query, string? priorFacility = null)
    {
        foreach (var key in keys)
        {
            string cursor = "";
            while (true)
            {
                var ids = priorFacility is null
                    ? await Keys(query, key, cursor, size)
                    : await Keys(query, key, cursor, size, priorFacility);
                if (ids.Length == 0)
                    break;

                await Replace(scope, ids);
                cursor = ids[^1];
            }
        }
    }

    sealed record Root(string Reference, string? CarrierId, string? CarrierName,
        string? CustomerId, string? CustomerName, string? EquipmentType);

    static string? OptionalString(NpgsqlDataReader row, int index) =>
        row.IsDBNull(index) ? null : row.GetString(index);

    async Task<Dictionary<string, Root>> ReadRoots(string[] ids)
    {
        await using var command = Command("""
            select l.id,l.reference,c.id,c.name,u.id,u.name,t.name
            from loads l
            left join carriers c on c.id=l.carrier_id
            left join customers u on u.id=l.customer_id
            left join equipment e on e.id=l.equipment_id
            left join equipment_types t on t.id=e.type_id
            where l.id=any($1)
            """, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        var roots = new Dictionary<string, Root>(StringComparer.Ordinal);
        while (await rows.ReadAsync())
            roots.Add(rows.GetString(0), new(rows.GetString(1), OptionalString(rows, 2),
                OptionalString(rows, 3), OptionalString(rows, 4), OptionalString(rows, 5),
                OptionalString(rows, 6)));
        return roots;
    }

    async Task<ILookup<string, T>> ReadChildren<T>(string query, string[] owners,
        Func<NpgsqlDataReader, T> map, Func<T, string> owner)
    {
        await using var command = Command(query, owners, SourceRowLimit + 1);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> children = [];
        while (await rows.ReadAsync())
        {
            if (children.Count == SourceRowLimit)
                throw new InvalidOperationException("Child page exceeds the source row limit.");
            children.Add(map(rows));
        }
        return children.ToLookup(owner, StringComparer.Ordinal);
    }

    sealed record OwnedItem(string LoadId, Item Item);

    Task<ILookup<string, OwnedItem>> ReadItems(string table, string[] owners) =>
        ReadChildren($"""
            select id,load_id,name from {table} where load_id=any($1) order by id collate "C" limit $2
            """,
            owners, row => new OwnedItem(row.GetString(1), new(row.GetString(0), row.GetString(2))),
            row => row.LoadId);

    static async Task<Dictionary<string, string>> ReadNames<T>(IMongoCollection<T> collection,
        FilterDefinition<T> filter, string[] ids, Func<T, string> key, Func<T, string> value)
    {
        if (ids.Length == 0)
            return new(StringComparer.Ordinal);

        var rows = await collection.Find(filter).Limit(SourceRowLimit + 1).ToListAsync();
        if (rows.Count > SourceRowLimit)
            throw new InvalidOperationException("MongoDB page exceeds the source row limit.");

        return rows.ToDictionary(key, value, StringComparer.Ordinal);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadRoots(ids);
        var missing = ids.Where(id => !loads.ContainsKey(id)).ToArray();
        if (missing.Length > 0)
            await Write("delete from documents where scope=$1 and root=any($2)", scope, missing);

        if (loads.Count == 0)
            return;

        var owners = loads.Keys.ToArray();
        var stops = await ReadChildren("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1)
            order by sequence,id limit $2
            """, owners, row => new Stop(row.GetString(0), row.GetString(1), row.GetInt32(2),
                row.GetString(3)), row => row.LoadId);
        var shipments = await ReadItems("shipments", owners);
        var events = await ReadItems("tracking_events", owners);
        var notes = await ReadItems("dispatch_notes", owners);

        var facilityIds = stops.SelectMany(group => group).Select(row => row.FacilityId)
            .Distinct(StringComparer.Ordinal).ToArray();
        var customerIds = loads.Values.Select(row => row.CustomerId).OfType<string>()
            .Distinct(StringComparer.Ordinal).ToArray();
        var carrierIds = loads.Values.Select(row => row.CarrierId).OfType<string>()
            .Distinct(StringComparer.Ordinal).ToArray();

        var facilityNames = await ReadNames(facilities, Builders<Facility>.Filter.In(row => row.Id, facilityIds),
            facilityIds, row => row.Id, row => row.Name);
        var preferenceNames = await ReadNames(preferences, Builders<Preferences>.Filter.In(row => row.Id, customerIds),
            customerIds, row => row.Id, row => row.Name);
        var profileNames = await ReadNames(profiles, Builders<Profile>.Filter.In(row => row.Id, carrierIds),
            carrierIds, row => row.Id, row => row.Name);

        var documents = loads.Select(pair => new Document(pair.Key, pair.Value.Reference,
            pair.Value.CarrierName, pair.Value.CustomerName, pair.Value.EquipmentType,
            pair.Value.CustomerId is { } customerId ? preferenceNames.GetValueOrDefault(customerId) : null,
            pair.Value.CarrierId is { } carrierId ? profileNames.GetValueOrDefault(carrierId) : null,
            stops[pair.Key].Select(row => new Visit(row.Id, row.Sequence,
                facilityNames.GetValueOrDefault(row.FacilityId))).ToArray(),
            shipments[pair.Key].Select(row => row.Item).ToArray(),
            events[pair.Key].Select(row => row.Item).ToArray(),
            notes[pair.Key].Select(row => row.Item).ToArray())).ToArray();

        await Write("""
            INSERT INTO documents (scope,root,body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            on conflict (scope,root) do update set body=excluded.body
            """, scope, JsonSerializer.Serialize(documents));
    }
}
