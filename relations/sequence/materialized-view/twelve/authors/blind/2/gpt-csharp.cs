using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;

    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoCollection<Facility> facilities;
    readonly IMongoCollection<Preferences> preferences;
    readonly IMongoCollection<Profile> profiles;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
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
            scope uuid references public.builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);

    static InvalidOperationException Unpublished() => new("No published view.");

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id ? id : throw Unpublished();
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return await command.ExecuteScalarAsync() switch
        {
            string json => JsonSerializer.Deserialize<Document>(json),
            DBNull => null,
            _ => throw Unpublished()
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
        Guid scope;
        string cursor;
        await using (var start = Command("""
            insert into builds(name,last_root) values($1,'')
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
            var ids = await Keys("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
                break;

            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids);
            cursor = ids[^1];
            await Execute("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from builds where name=$1 and last_root is null", name);
        await Execute("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        var images = new[] { before, after };
        switch (after ?? before)
        {
            case Load:
                await RefreshRoots(scope, images.OfType<Load>().Select(load => load.Id));
                break;
            case Stop:
                await RefreshRoots(scope, images.OfType<Stop>().Select(stop => stop.LoadId));
                break;
            case Shipment:
                await RefreshRoots(scope, images.OfType<Shipment>().Select(item => item.LoadId));
                break;
            case TrackingEvent:
                await RefreshRoots(scope, images.OfType<TrackingEvent>().Select(item => item.LoadId));
                break;
            case DispatchNote:
                await RefreshRoots(scope, images.OfType<DispatchNote>().Select(item => item.LoadId));
                break;
            case Facility:
                await RefreshFacilities(scope, images.OfType<Facility>().Select(facility => facility.Id));
                break;
            case Carrier:
                await RefreshOwners(scope, images.OfType<Carrier>().Select(carrier => carrier.Id), CarrierOwners);
                break;
            case Profile:
                await RefreshOwners(scope, images.OfType<Profile>().Select(profile => profile.Id), """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where l.carrier_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Customer:
                await RefreshOwners(scope, images.OfType<Customer>().Select(customer => customer.Id), CustomerOwners);
                break;
            case Preferences:
                await RefreshOwners(scope, images.OfType<Preferences>().Select(preference => preference.Id), """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where l.customer_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Equipment:
                await RefreshOwners(scope, images.OfType<Equipment>().Select(equipment => equipment.Id), """
                    select id from loads where equipment_id=$1 and id>$2 order by id limit $3
                    """);
                break;
            case EquipmentType:
                await RefreshOwners(scope, images.OfType<EquipmentType>().Select(type => type.Id), """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    const string CarrierOwners = "select id from loads where carrier_id=$1 and id>$2 order by id limit $3";
    const string CustomerOwners = "select id from loads where customer_id=$1 and id>$2 order by id limit $3";

    async Task RefreshRoots(Guid scope, IEnumerable<string> ids)
    {
        foreach (var batch in ids.Distinct(StringComparer.Ordinal).Chunk(size))
            await Replace(scope, batch);
    }

    async Task RefreshOwners(Guid scope, IEnumerable<string> keys, string query)
    {
        foreach (var key in keys.Distinct(StringComparer.Ordinal))
            await RefreshOwnerPages(scope, key, query);
    }

    Task RefreshFacilities(Guid scope, IEnumerable<string> keys)
    {
        var ids = keys.Distinct(StringComparer.Ordinal).ToArray();
        if (ids.Length == 1)
            return RefreshOwnerPages(scope, ids[0], """
                select distinct s.load_id from stops s join loads l on l.id=s.load_id
                where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                """);

        return RefreshOwnerPages(scope, ids, """
            select distinct s.load_id from stops s join loads l on l.id=s.load_id
            where s.facility_id=any($1) and s.load_id>$2 order by s.load_id limit $3
            """);
    }

    async Task RefreshOwnerPages(Guid scope, object key, string query)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, key, cursor, size);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    sealed record LoadRow(string Id, string Reference, string? CarrierId, string? CarrierName,
        string? CustomerId, string? CustomerName, string? EquipmentType);

    static string? OptionalString(NpgsqlDataReader rows, int ordinal) =>
        rows.IsDBNull(ordinal) ? null : rows.GetString(ordinal);

    async Task<List<LoadRow>> ReadLoads(string[] ids)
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
        List<LoadRow> loads = [];
        while (await rows.ReadAsync())
            loads.Add(new(rows.GetString(0), rows.GetString(1), OptionalString(rows, 2),
                OptionalString(rows, 3), OptionalString(rows, 4), OptionalString(rows, 5),
                OptionalString(rows, 6)));
        return loads;
    }

    async Task<List<Stop>> ReadStops(string[] ids)
    {
        await using var command = Command("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1)
            limit 101
            """, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        List<Stop> stops = [];
        while (await rows.ReadAsync())
            stops.Add(new(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
        CheckLimit(stops.Count, "Stop");
        return stops;
    }

    async Task<ILookup<string, Item>> ReadItems(string table, string[] ids)
    {
        await using var command = Command($"""
            select id,load_id,name from {table} where load_id=any($1)
            order by id collate "C" limit 101
            """, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        List<(string Owner, Item Item)> items = [];
        while (await rows.ReadAsync())
            items.Add((rows.GetString(1), new Item(rows.GetString(0), rows.GetString(2))));
        CheckLimit(items.Count, table);
        return items.ToLookup(item => item.Owner, item => item.Item, StringComparer.Ordinal);
    }

    static void CheckLimit(int count, string source)
    {
        if (count > SourceRowLimit)
            throw new InvalidOperationException($"{source} page exceeds the source row limit.");
    }

    static async Task<Dictionary<string, string>> ReadNames<T>(IMongoCollection<T> collection,
        IEnumerable<string> keys, System.Linq.Expressions.Expression<Func<T, string>> id,
        Func<T, string> getName)
    {
        var ids = keys.Distinct(StringComparer.Ordinal).ToArray();
        if (ids.Length == 0)
            return [];

        var rows = await collection.Find(Builders<T>.Filter.In(id, ids))
            .Limit(SourceRowLimit + 1).ToListAsync();
        CheckLimit(rows.Count, typeof(T).Name);
        return rows.ToDictionary(id.Compile(), getName, StringComparer.Ordinal);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadLoads(ids);
        if (loads.Count > 0)
        {
            var roots = loads.Select(load => load.Id).ToArray();
            var stops = await ReadStops(roots);
            var shipments = await ReadItems("shipments", roots);
            var events = await ReadItems("tracking_events", roots);
            var notes = await ReadItems("dispatch_notes", roots);
            var facilityNames = await ReadNames(facilities, stops.Select(stop => stop.FacilityId),
                facility => facility.Id, facility => facility.Name);
            var preferenceNames = await ReadNames(preferences, loads.Select(load => load.CustomerId).OfType<string>(),
                preference => preference.Id, preference => preference.Name);
            var profileNames = await ReadNames(profiles, loads.Select(load => load.CarrierId).OfType<string>(),
                profile => profile.Id, profile => profile.Name);
            var visits = stops.OrderBy(stop => stop.Sequence)
                .ThenBy(stop => stop.Id, StringComparer.Ordinal)
                .ToLookup(stop => stop.LoadId,
                    stop => new Visit(stop.Id, stop.Sequence, facilityNames.GetValueOrDefault(stop.FacilityId)),
                    StringComparer.Ordinal);
            var documents = loads.Select(load => new Document(load.Id, load.Reference, load.CarrierName,
                load.CustomerName, load.EquipmentType,
                load.CustomerId is null ? null : preferenceNames.GetValueOrDefault(load.CustomerId),
                load.CarrierId is null ? null : profileNames.GetValueOrDefault(load.CarrierId),
                visits[load.Id].ToArray(), shipments[load.Id].ToArray(), events[load.Id].ToArray(),
                notes[load.Id].ToArray()));

            await Execute("""
                INSERT INTO documents (scope,root,body)
                select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                on conflict(scope,root) do update set body=excluded.body
                """, scope, JsonSerializer.Serialize(documents));
        }

        if (loads.Count < ids.Length)
        {
            var missing = ids.Except(loads.Select(load => load.Id), StringComparer.Ordinal).ToArray();
            await Execute("delete from documents where scope=$1 and root=any($2)", scope, missing);
        }
    }
}
