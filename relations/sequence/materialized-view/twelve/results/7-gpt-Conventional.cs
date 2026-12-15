using System.Data;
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

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.operators = operators;
        this.name = name;
        this.size = size;
        facilities = db.GetCollection<Facility>("facilities");
        preferences = db.GetCollection<Preferences>("preferences");
        profiles = db.GetCollection<Profile>("profiles");
    }

    NpgsqlCommand Command(string text, params object[] values) => Command(sql, text, values);

    static NpgsqlCommand Command(NpgsqlConnection connection, string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, connection);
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
            id uuid primary key, name text not null, last_root text);
        create unique index if not exists build_state on public.builds(name,(last_root is null));
        create table if not exists public.documents(
            scope uuid references public.builds(id) on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);

    public async Task<Document?> GetAsync(string id)
    {
        await using var connection = await operators.OpenConnectionAsync();
        await using var command = Command(connection, """
            select d.body from public.builds b
            left join public.documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return row.IsDBNull(0) ? null : JsonSerializer.Deserialize<Document>(row.GetString(0));
    }

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id
            : throw new InvalidOperationException("No published view.");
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
        await using (var start = Command("""
            insert into public.builds(name,last_root,id) values($1,'',$2)
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id
            """, name, Guid.NewGuid()))
        {
            scope = (Guid)(await start.ExecuteScalarAsync())!;
        }

        while (true)
        {
            await using var page = await sql.BeginTransactionAsync();
            await Execute("set local search_path to public, pg_temp");
            // Lock the checkpoint so concurrent attempts for this generation advance it in order.
            await using var checkpoint = Command("select last_root from public.builds where id=$1 for update", scope);
            if (await checkpoint.ExecuteScalarAsync() is not string cursor)
                return;

            var ids = await Keys("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
            {
                await Execute("delete from public.builds where name=$1 and last_root is null", name);
                await Execute("update public.builds set last_root=null where id=$1", scope);
                await page.CommitAsync();
                return;
            }

            await Replace(scope, ids);
            await Execute("update public.builds set last_root=$2 where id=$1", scope, ids[^1]);
            await page.CommitAsync();
        }
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync(IsolationLevel.RepeatableRead);
        await Execute("set local search_path to public, pg_temp");
        var scope = await Published();
        (string[] keys, string? ownersQuery) = (after ?? before) switch
        {
            Load => (ChangeKeys<Load>(before, after, l => l.Id), null),
            Stop => (ChangeKeys<Stop>(before, after, s => s.LoadId), null),
            Shipment => (ChangeKeys<Shipment>(before, after, s => s.LoadId), null),
            TrackingEvent => (ChangeKeys<TrackingEvent>(before, after, e => e.LoadId), null),
            DispatchNote => (ChangeKeys<DispatchNote>(before, after, n => n.LoadId), null),
            Facility => (ChangeKeys<Facility>(before, after, f => f.Id), """
                select distinct s.load_id from stops s join loads l on l.id=s.load_id
                where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                """),
            Carrier => (ChangeKeys<Carrier>(before, after, c => c.Id),
                "select id from loads where carrier_id=$1 and id>$2 order by id limit $3"),
            Customer => (ChangeKeys<Customer>(before, after, c => c.Id),
                "select id from loads where customer_id=$1 and id>$2 order by id limit $3"),
            Equipment => (ChangeKeys<Equipment>(before, after, e => e.Id),
                "select id from loads where equipment_id=$1 and id>$2 order by id limit $3"),
            EquipmentType => (ChangeKeys<EquipmentType>(before, after, e => e.Id), """
                select l.id from equipment e join loads l on l.equipment_id=e.id
                where e.type_id=$1 and l.id>$2 order by l.id limit $3
                """),
            Preferences => (ChangeKeys<Preferences>(before, after, p => p.Id), """
                select l.id from loads l join customers c on c.id=l.customer_id
                where l.customer_id=$1 and l.id>$2 order by l.id limit $3
                """),
            Profile => (ChangeKeys<Profile>(before, after, p => p.Id), """
                select l.id from loads l join carriers c on c.id=l.carrier_id
                where l.carrier_id=$1 and l.id>$2 order by l.id limit $3
                """),
            _ => throw new ArgumentException("Unsupported change.")
        };

        if (ownersQuery is null)
        {
            foreach (var batch in keys.Chunk(size))
                await Replace(scope, batch);
        }
        else
        {
            await RefreshOwners(scope, keys, ownersQuery);
        }
        await change.CommitAsync();
    }

    static string[] ChangeKeys<T>(object? before, object? after, Func<T, string> key) where T : class =>
        new[] { before, after }.OfType<T>().Select(key).Distinct(StringComparer.Ordinal).ToArray();

    async Task RefreshOwners(Guid scope, string[] keys, string query)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, keys[0], cursor, size);
            if (keys.Length == 2)
            {
                // A Load can use both Facility IDs when an ID changes. Merge before refreshing.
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

    sealed record LoadRow(string Id, string Reference, string? CarrierId, string? CarrierName,
        string? CustomerId, string? CustomerName, string? EquipmentType);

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
            loads.Add(new(rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string,
                rows[4] as string, rows[5] as string, rows[6] as string));
        return loads;
    }

    async Task<List<T>> ReadChildren<T>(string query, string[] owners, string source, Func<NpgsqlDataReader, T> map)
    {
        await using var command = Command(query, (object)owners);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> children = [];
        while (await rows.ReadAsync())
        {
            if (children.Count == SourceRowLimit)
                throw new InvalidOperationException($"{source} page exceeds the source row limit.");
            children.Add(map(rows));
        }
        return children;
    }

    async Task<ILookup<string, Item>> ReadItems(string query, string[] owners, string source)
    {
        var rows = await ReadChildren(query, owners, source,
            row => (LoadId: row.GetString(1), Item: new Item(row.GetString(0), row.GetString(2))));
        return rows.ToLookup(row => row.LoadId, row => row.Item);
    }

    static async Task<Dictionary<string, string>> ReadNames<T>(IMongoCollection<T> collection,
        IEnumerable<string> ids, Func<T, string> id, Func<T, string> name)
    {
        var keys = ids.Distinct(StringComparer.Ordinal).ToArray();
        if (keys.Length == 0)
            return [];

        var filter = Builders<T>.Filter.In("_id", keys);
        var matches = await collection.Find(filter).Limit(SourceRowLimit + 1).ToListAsync();
        if (matches.Count > SourceRowLimit)
            throw new InvalidOperationException($"{collection.CollectionNamespace.CollectionName} page exceeds the source row limit.");
        return matches.ToDictionary(id, name, StringComparer.Ordinal);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadLoads(ids);
        var owners = loads.Select(l => l.Id).ToArray();
        var missing = ids.Except(owners, StringComparer.Ordinal).ToArray();
        if (missing.Length > 0)
            await Execute("delete from documents where scope=$1 and root=any($2)", scope, missing);
        if (owners.Length == 0)
            return;

        var stops = await ReadChildren("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1)
            order by sequence,id limit 101
            """, owners, "Stop", row => (Id: row.GetString(0), LoadId: row.GetString(1),
                Sequence: row.GetInt32(2), FacilityId: row[3] as string));
        var shipments = await ReadItems("""
            select id,load_id,name from shipments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, "Shipment");
        var events = await ReadItems("""
            select id,load_id,name from tracking_events where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, "Tracking event");
        var notes = await ReadItems("""
            select id,load_id,name from dispatch_notes where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, "Dispatch note");

        var facilityNames = await ReadNames(facilities, stops.Select(s => s.FacilityId).OfType<string>(),
            f => f.Id, f => f.Name);
        var preferenceNames = await ReadNames(preferences, loads.Select(l => l.CustomerId).OfType<string>(),
            p => p.Id, p => p.Name);
        var profileNames = await ReadNames(profiles, loads.Select(l => l.CarrierId).OfType<string>(),
            p => p.Id, p => p.Name);

        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence,
            s.FacilityId is null ? null : facilityNames.GetValueOrDefault(s.FacilityId)));
        var documents = loads.Select(l => new Document(l.Id, l.Reference, l.CarrierName, l.CustomerName,
            l.EquipmentType, l.CustomerId is null ? null : preferenceNames.GetValueOrDefault(l.CustomerId),
            l.CarrierId is null ? null : profileNames.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray()));
        await Execute("""
            INSERT INTO documents (scope,root,body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            on conflict(scope,root) do update set body=excluded.body
            """, scope, JsonSerializer.Serialize(documents));
    }
}
