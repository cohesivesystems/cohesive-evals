using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;
    const int OverflowProbe = SourceRowLimit + 1;

    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoCollection<Facility> facilities;
    readonly IMongoCollection<Preferences> preferences;
    readonly IMongoCollection<Profile> profiles;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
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
        create table if not exists public.builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text);
        create unique index if not exists build_state on public.builds(name,(last_root is null));
        create table if not exists public.documents(
            scope uuid references public.builds(id) on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);

    async Task<Guid> Published()
    {
        await using var command = Command("select id from public.builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from public.builds b
            left join public.documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var rows = await command.ExecuteReaderAsync();
        if (!await rows.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return rows.IsDBNull(0) ? null : JsonSerializer.Deserialize<Document>(rows.GetString(0));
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
        // An empty cursor precedes every legal Load ID.
        Guid scope;
        string cursor;
        await using (var start = Command("""
            insert into public.builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name))
        await using (var row = await start.ExecuteReaderAsync())
        {
            await row.ReadAsync();
            scope = row.GetGuid(0);
            cursor = row.GetString(1);
        }
        while (true)
        {
            var ids = await Keys("select id from public.loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
                break;
            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids);
            await Execute("update public.builds set last_root=$2 where id=$1", scope, ids[^1]);
            await page.CommitAsync();
            cursor = ids[^1];
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from public.builds where name=$1 and last_root is null", name);
        await Execute("update public.builds set last_root=null where id=$1", scope);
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
                await RefreshRoots(scope, ImageKeys<Load>(images, l => l.Id));
                break;
            case Stop:
                await RefreshRoots(scope, ImageKeys<Stop>(images, s => s.LoadId));
                break;
            case Shipment:
                await RefreshRoots(scope, ImageKeys<Shipment>(images, s => s.LoadId));
                break;
            case TrackingEvent:
                await RefreshRoots(scope, ImageKeys<TrackingEvent>(images, e => e.LoadId));
                break;
            case DispatchNote:
                await RefreshRoots(scope, ImageKeys<DispatchNote>(images, n => n.LoadId));
                break;
            case Facility:
                await RefreshOwners(scope, ImageKeys<Facility>(images, f => f.Id), """
                    select distinct s.load_id from public.stops s join public.loads l on l.id=s.load_id
                    where s.facility_id {0} and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case Carrier:
                await RefreshOwners(scope, ImageKeys<Carrier>(images, c => c.Id), """
                    select id from public.loads where carrier_id {0} and id>$2 order by id limit $3
                    """);
                break;
            case Customer:
                await RefreshOwners(scope, ImageKeys<Customer>(images, c => c.Id), """
                    select id from public.loads where customer_id {0} and id>$2 order by id limit $3
                    """);
                break;
            case Equipment:
                await RefreshOwners(scope, ImageKeys<Equipment>(images, e => e.Id), """
                    select id from public.loads where equipment_id {0} and id>$2 order by id limit $3
                    """);
                break;
            case EquipmentType:
                await RefreshOwners(scope, ImageKeys<EquipmentType>(images, t => t.Id), """
                    select l.id from public.equipment e join public.loads l on l.equipment_id=e.id
                    where e.type_id {0} and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences:
                await RefreshOwners(scope, ImageKeys<Preferences>(images, p => p.Id), """
                    select l.id from public.loads l join public.customers c on c.id=l.customer_id
                    where l.customer_id {0} and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Profile:
                await RefreshOwners(scope, ImageKeys<Profile>(images, p => p.Id), """
                    select l.id from public.loads l join public.carriers c on c.id=l.carrier_id
                    where l.carrier_id {0} and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    static string[] ImageKeys<T>(object?[] images, Func<T, string> key) =>
        images.OfType<T>().Select(key).Distinct(StringComparer.Ordinal).ToArray();

    async Task RefreshRoots(Guid scope, string[] ids)
    {
        foreach (var batch in ids.Chunk(size))
            await Replace(scope, batch);
    }

    async Task RefreshOwners(Guid scope, string[] keys, string queryTemplate)
    {
        // If an ID changes, page both IDs in one ordered stream so a shared owner is refreshed once.
        var query = string.Format(queryTemplate, keys.Length == 1 ? "= $1" : "in ($1,$4)");
        string cursor = "";
        while (true)
        {
            var ids = keys.Length == 1
                ? await Keys(query, keys[0], cursor, size)
                : await Keys(query, keys[0], cursor, size, keys[1]);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    sealed record Root(string Id, string Reference, string? CarrierName, string? CustomerName,
        string? EquipmentType, string? CustomerId, string? CarrierId);

    static string? OptionalString(NpgsqlDataReader rows, int ordinal) =>
        rows.IsDBNull(ordinal) ? null : rows.GetString(ordinal);

    async Task<List<T>> ReadRows<T>(string query, string[] ids, Func<NpgsqlDataReader, T> map, string? boundedSource = null)
    {
        await using var command = Command(query, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (boundedSource is not null && result.Count == SourceRowLimit)
                throw new InvalidOperationException($"{boundedSource} page exceeds the source row limit.");
            result.Add(map(rows));
        }
        return result;
    }

    static async Task<Dictionary<string, string>> ReadNames<T>(IMongoCollection<T> collection,
        System.Linq.Expressions.Expression<Func<T, string>> id, IEnumerable<string> keys, Func<T, string> getName)
    {
        var ids = keys.Distinct(StringComparer.Ordinal).ToArray();
        if (ids.Length == 0)
            return [];

        var matches = await collection.Find(Builders<T>.Filter.In(id, ids)).Limit(OverflowProbe).ToListAsync();
        if (matches.Count > SourceRowLimit)
            throw new InvalidOperationException("MongoDB page exceeds the source row limit.");
        return matches.ToDictionary(id.Compile(), getName, StringComparer.Ordinal);
    }

    async Task<ILookup<string, Item>> ReadItems(string table, string[] owners)
    {
        var items = await ReadRows($"""
            select id,load_id,name from public.{table} where load_id=any($1) limit {OverflowProbe}
            """, owners, row => (Owner: row.GetString(1), Item: new Item(row.GetString(0), row.GetString(2))), table);
        return items.OrderBy(x => x.Item.Id, StringComparer.Ordinal).ToLookup(x => x.Owner, x => x.Item);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadRows("""
            select l.id,l.reference,c.name,u.name,t.name,u.id,c.id
            from public.loads l
            left join public.carriers c on c.id=l.carrier_id
            left join public.customers u on u.id=l.customer_id
            left join public.equipment e on e.id=l.equipment_id
            left join public.equipment_types t on t.id=e.type_id
            where l.id=any($1)
            """, ids, row => new Root(row.GetString(0), row.GetString(1), OptionalString(row, 2),
                OptionalString(row, 3), OptionalString(row, 4), OptionalString(row, 5), OptionalString(row, 6)));

        if (loads.Count == 0)
        {
            await Execute("delete from public.documents where scope=$1 and root=any($2)", scope, ids);
            return;
        }

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await ReadRows($"""
            select id,load_id,sequence,facility_id from public.stops
            where load_id=any($1) order by sequence,id limit {OverflowProbe}
            """, owners, row => new Stop(row.GetString(0), row.GetString(1), row.GetInt32(2), row.GetString(3)), "Stop");
        var shipments = await ReadItems("shipments", owners);
        var events = await ReadItems("tracking_events", owners);
        var notes = await ReadItems("dispatch_notes", owners);

        var facilityNames = await ReadNames(facilities, f => f.Id, stops.Select(s => s.FacilityId), f => f.Name);
        var preferenceNames = await ReadNames(preferences, p => p.Id, loads.Select(l => l.CustomerId).OfType<string>(), p => p.Name);
        var profileNames = await ReadNames(profiles, p => p.Id, loads.Select(l => l.CarrierId).OfType<string>(), p => p.Name);
        var visits = stops.ToLookup(s => s.LoadId,
            s => new Visit(s.Id, s.Sequence, facilityNames.GetValueOrDefault(s.FacilityId)));

        var documents = loads.Select(l => new Document(l.Id, l.Reference, l.CarrierName, l.CustomerName,
            l.EquipmentType, l.CustomerId is null ? null : preferenceNames.GetValueOrDefault(l.CustomerId),
            l.CarrierId is null ? null : profileNames.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray()));
        var body = JsonSerializer.Serialize(documents);
        await Execute("delete from public.documents where scope=$1 and root=any($2)", scope, ids);
        await Execute("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, body);
    }
}
