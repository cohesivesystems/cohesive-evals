using System.Text.Json;
using MongoDB.Driver;
using System.Linq.Expressions;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.db = db;
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    public Task InitializeAsync() => Command("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """).ExecuteNonQueryAsync();

    async Task<Guid> Published() =>
        await Command("select id from builds where name=$1 and last_root is null", name)
            .ExecuteScalarAsync() is Guid id ? id : throw new InvalidOperationException("No published view.");

    public async Task<Document?> GetAsync(string id)
    {
        var body = await Command("select body from documents where scope=$1 and root=$2", await Published(), id)
            .ExecuteScalarAsync();
        return body is string json ? JsonSerializer.Deserialize<Document>(json) : null;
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
        await using var start = Command("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name);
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
            await Command("update builds set last_root=$2 where id=$1", scope, cursor).ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", name).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    const string ByCarrier = "select id from loads where carrier_id=$1 and id>$2 order by id limit $3";
    const string ByCustomer = "select id from loads where customer_id=$1 and id>$2 order by id limit $3";

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var scope = await Published();
        var changed = new object?[] { before, after }.Where(x => x != null).ToArray();
        if (changed.Length == 0)
            throw new ArgumentException("Unsupported change.");
        await using var change = await sql.BeginTransactionAsync();
        static string[] D(IEnumerable<string?> v) => v.Where(x => !string.IsNullOrEmpty(x)).Select(x => x!).Distinct().ToArray();
        switch (changed[0])
        {
            case Load:
                await ReplaceAll(scope, D(changed.OfType<Load>().Select(x => x.Id)));
                break;
            case Stop:
                await ReplaceAll(scope, D(changed.OfType<Stop>().Select(x => x.LoadId)));
                break;
            case Shipment:
                await ReplaceAll(scope, D(changed.OfType<Shipment>().Select(x => x.LoadId)));
                break;
            case TrackingEvent:
                await ReplaceAll(scope, D(changed.OfType<TrackingEvent>().Select(x => x.LoadId)));
                break;
            case DispatchNote:
                await ReplaceAll(scope, D(changed.OfType<DispatchNote>().Select(x => x.LoadId)));
                break;
            case Facility:
                foreach (var k in D(changed.OfType<Facility>().Select(x => x.Id)))
                    await RefreshOwners(scope, k, "select distinct s.load_id from stops s join loads l on l.id=s.load_id where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3");
                break;
            case Carrier:
                foreach (var k in D(changed.OfType<Carrier>().Select(x => x.Id)))
                    await RefreshOwners(scope, k, ByCarrier);
                break;
            case Profile:
                foreach (var k in D(changed.OfType<Profile>().Select(x => x.Id)))
                    await RefreshOwners(scope, k, ByCarrier);
                break;
            case Customer:
                foreach (var k in D(changed.OfType<Customer>().Select(x => x.Id)))
                    await RefreshOwners(scope, k, ByCustomer);
                break;
            case Preferences:
                foreach (var k in D(changed.OfType<Preferences>().Select(x => x.Id)))
                    await RefreshOwners(scope, k, ByCustomer);
                break;
            case Equipment:
                foreach (var k in D(changed.OfType<Equipment>().Select(x => x.Id)))
                    await RefreshOwners(scope, k, "select id from loads where equipment_id=$1 and id>$2 order by id limit $3");
                break;
            case EquipmentType:
                foreach (var k in D(changed.OfType<EquipmentType>().Select(x => x.Id)))
                    await RefreshOwners(scope, k, "select l.id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1 and l.id>$2 order by l.id limit $3");
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    async Task ReplaceAll(Guid scope, string[] ids)
    {
        foreach (var batch in ids.Chunk(size))
            await Replace(scope, batch);
    }

    async Task RefreshOwners(Guid scope, string key, string query)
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

    async Task<Dictionary<string, string?>> Lookup(string query, IEnumerable<string?> keys)
    {
        var ids = keys.Where(k => k != null).Select(k => k!).Distinct().ToArray();
        Dictionary<string, string?> map = [];
        if (ids.Length == 0)
            return map;
        await using var command = Command(query, (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
            map[rows.GetString(0)] = rows.IsDBNull(1) ? null : rows.GetString(1);
        return map;
    }

    async Task<Dictionary<string, string>> Names<TDoc>(string collection, IEnumerable<string?> keys,
        Expression<Func<TDoc, string>> id, Func<TDoc, string> idOf, Func<TDoc, string> nameOf)
    {
        var ids = keys.Where(k => !string.IsNullOrEmpty(k)).Select(k => k!).Distinct().ToArray();
        Dictionary<string, string> map = [];
        if (ids.Length == 0)
            return map;
        var found = await db.GetCollection<TDoc>(collection)
            .Find(Builders<TDoc>.Filter.In(id, ids)).Limit(101).ToListAsync();
        if (found.Count > 100)
            throw new InvalidOperationException("Mongo read exceeds the source row limit.");
        foreach (var d in found)
            map[idOf(d)] = nameOf(d);
        return map;
    }

    async Task<ILookup<string, Item>> Children(string table, string[] loadIds)
    {
        List<(string Load, Item Item)> list = [];
        await using var command = Command(
            $"select id,load_id,name from {table} where load_id=ANY($1) order by id limit 101", (object)loadIds);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
            list.Add((rows.GetString(1), new Item(rows.GetString(0), rows.IsDBNull(2) ? "" : rows.GetString(2))));
        if (list.Count > 100)
            throw new InvalidOperationException("Child page exceeds the source row limit.");
        return list.ToLookup(x => x.Load, x => x.Item);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        List<(string Id, string Reference, string? Carrier, string? Customer, string? Equipment)> loads = [];
        await using (var command = Command(
            "select id,reference,carrier_id,customer_id,equipment_id from loads where id=ANY($1) order by id", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.IsDBNull(1) ? "" : rows.GetString(1),
                    rows.IsDBNull(2) ? null : rows.GetString(2),
                    rows.IsDBNull(3) ? null : rows.GetString(3),
                    rows.IsDBNull(4) ? null : rows.GetString(4)));

        List<Document> documents = [];
        if (loads.Count > 0)
        {
            var keys = loads.Select(l => l.Id).ToArray();
            List<Stop> stops = [];
            await using (var command = Command("""
                select id,load_id,sequence,facility_id from stops where load_id=ANY($1)
                order by sequence,id limit 101
                """, (object)keys))
            await using (var rows = await command.ExecuteReaderAsync())
                while (await rows.ReadAsync())
                    stops.Add(new(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
            if (stops.Count > 100)
                throw new InvalidOperationException("Stop page exceeds the source row limit.");
            var shipments = await Children("shipments", keys);
            var events = await Children("tracking_events", keys);
            var notes = await Children("dispatch_notes", keys);

            var carriers = await Lookup("select id,name from carriers where id=ANY($1)", loads.Select(l => l.Carrier));
            var customers = await Lookup("select id,name from customers where id=ANY($1)", loads.Select(l => l.Customer));
            var equipment = await Lookup("select id,type_id from equipment where id=ANY($1)", loads.Select(l => l.Equipment));
            var types = await Lookup("select id,name from equipment_types where id=ANY($1)", equipment.Values);

            var facilityNames = await Names<Facility>("facilities", stops.Select(s => s.FacilityId), x => x.Id, x => x.Id, x => x.Name);
            var prefs = await Names<Preferences>("preferences", customers.Keys, x => x.Id, x => x.Id, x => x.Name);
            var profiles = await Names<Profile>("profiles", carriers.Keys, x => x.Id, x => x.Id, x => x.Name);

            var byLoad = stops.ToLookup(s => s.LoadId);
            foreach (var l in loads)
            {
                string? type = null;
                if (l.Equipment != null && equipment.TryGetValue(l.Equipment, out var tid) && tid != null)
                    types.TryGetValue(tid, out type);
                documents.Add(new Document(l.Id, l.Reference,
                    l.Carrier != null ? carriers.GetValueOrDefault(l.Carrier) : null,
                    l.Customer != null ? customers.GetValueOrDefault(l.Customer) : null,
                    type,
                    l.Customer != null && customers.ContainsKey(l.Customer) ? prefs.GetValueOrDefault(l.Customer) : null,
                    l.Carrier != null && carriers.ContainsKey(l.Carrier) ? profiles.GetValueOrDefault(l.Carrier) : null,
                    byLoad[l.Id].Select(s => new Visit(s.Id, s.Sequence, facilityNames.GetValueOrDefault(s.FacilityId))).ToArray(),
                    shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray()));
            }
        }
        await Command("delete from documents where scope=$1 and root=ANY($2)", scope, ids).ExecuteNonQueryAsync();
        if (documents.Count > 0)
            await Command("""
                INSERT INTO documents (scope,root,body) select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
