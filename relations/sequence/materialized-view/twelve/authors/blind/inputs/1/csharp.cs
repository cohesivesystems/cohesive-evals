using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int Cap = 100;
    readonly NpgsqlConnection sql;
    readonly IMongoDatabase db;
    readonly string name;
    readonly int size;

    sealed record Target(Guid Scope, string? Last); // Last != null: building generation, only roots <= Last are kept current.

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.db = db;
        this.name = name;
        this.size = size;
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
            .ExecuteScalarAsync() is Guid id ? id
            : throw new InvalidOperationException("No published view; initial backfill has not completed.");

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
            await Replace([new Target(scope, null)], ids);
            cursor = ids[^1];
            await Command("update builds set last_root=$2 where id=$1", scope, cursor).ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", name).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (before is TrackingEvent prior && after is TrackingEvent next && prior.LoadId != next.LoadId)
        {
            await ApplyAsync<T>(before, null);
            await ApplyAsync<T>(null, after);
            return;
        }
        await using var change = await sql.BeginTransactionAsync();
        var published = await Published();
        List<Target> targets = [new Target(published, null)];
        await using (var building = await Command(
            "select id,last_root from builds where name=$1 and last_root is not null", name).ExecuteReaderAsync())
            while (await building.ReadAsync())
                targets.Add(new Target(building.GetGuid(0), building.GetString(1)));

        object?[] images = [after ?? before];
        var present = images.Where(i => i != null).ToArray();
        if (present.Length == 0)
        {
            await change.CommitAsync();
            return;
        }
        string[] D(IEnumerable<string?> v) => v.Where(x => x != null).Select(x => x!).Distinct().ToArray();

        switch (present[0])
        {
            case Load:
                await Direct(targets, D(present.OfType<Load>().Select(x => x.Id)));
                break;
            case Stop:
                await Direct(targets, D(present.OfType<Stop>().Select(x => x.LoadId)));
                break;
            case Shipment:
                await Direct(targets, D(present.OfType<Shipment>().Select(x => x.LoadId)));
                break;
            case TrackingEvent:
                await Direct(targets, D(present.OfType<TrackingEvent>().Select(x => x.LoadId)));
                break;
            case DispatchNote:
                await Direct(targets, D(present.OfType<DispatchNote>().Select(x => x.LoadId)));
                break;
            case Facility:
                foreach (var key in D(present.OfType<Facility>().Select(x => x.Id)))
                    await Fan(targets, key, """
                        select distinct s.load_id from stops s join loads l on l.id=s.load_id
                        where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                        """);
                break;
            case Preferences:
                foreach (var key in D(present.OfType<Preferences>().Select(x => x.Id)))
                    await Fan(targets, key, "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
            case Profile:
                foreach (var key in D(present.OfType<Profile>().Select(x => x.Id)))
                    await Fan(targets, key, "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
                break;
            case Carrier:
                foreach (var key in D(present.OfType<Carrier>().Select(x => x.Id)))
                    await Fan(targets, key, "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
                break;
            case Customer:
                foreach (var key in D(present.OfType<Customer>().Select(x => x.Id)))
                    await Fan(targets, key, "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
            case Equipment:
                foreach (var key in D(present.OfType<Equipment>().Select(x => x.Id)))
                    await Fan(targets, key, "select id from loads where equipment_id=$1 and id>$2 order by id limit $3");
                break;
            case EquipmentType:
                foreach (var key in D(present.OfType<EquipmentType>().Select(x => x.Id)))
                    await Fan(targets, key, """
                        select l.id from loads l join equipment e on e.id=l.equipment_id
                        where e.type_id=$1 and l.id>$2 order by l.id limit $3
                        """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    async Task Direct(List<Target> targets, string[] owners)
    {
        foreach (var batch in owners.Chunk(size))
            await Replace(targets, batch);
    }

    async Task Fan(List<Target> targets, string key, string query)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, key, cursor, size);
            if (ids.Length == 0)
                return;
            await Replace(targets, ids);
            cursor = ids[^1];
        }
    }

    async Task<Dictionary<string, string>> Lookup(string collection, string[] keys)
    {
        if (keys.Length == 0)
            return [];
        var rows = await db.GetCollection<Facility>(collection)
            .Find(Builders<Facility>.Filter.In(f => f.Id, keys)).Limit(Cap + 1).ToListAsync();
        if (rows.Count > Cap)
            throw new InvalidOperationException("Lookup exceeds the source row limit.");
        return rows.ToDictionary(r => r.Id, r => r.Name);
    }

    async Task<ILookup<string, (string Id, string? Name, int Sequence, string? Extra)>> Children(
        string query, string[] owners)
    {
        List<(string Owner, (string, string?, int, string?) Row)> list = [];
        await using var command = Command(query, (object)owners);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (list.Count == Cap)
                throw new InvalidOperationException("Child rows exceed the source row limit.");
            list.Add((rows.GetString(1), query.Contains("facility_id")
                ? (rows.GetString(0), null, rows.GetInt32(2), rows.GetString(3))
                : (rows.GetString(0), rows.IsDBNull(2) ? null : rows.GetString(2), 0, null)));
        }
        return list.ToLookup(x => x.Owner, x => x.Row);
    }

    async Task Replace(List<Target> targets, string[] ids)
    {
        var loads = new Dictionary<string, (string? Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? Type)>();
        await using (var rows = await Command("""
            select l.id,l.reference,ca.id,ca.name,cu.id,cu.name,t.name from loads l
            left join carriers ca on ca.id=l.carrier_id
            left join customers cu on cu.id=l.customer_id
            left join equipment e on e.id=l.equipment_id
            left join equipment_types t on t.id=e.type_id
            where l.id=any($1)
            """, (object)ids).ExecuteReaderAsync())
            while (await rows.ReadAsync())
            {
                string? S(int i) => rows.IsDBNull(i) ? null : rows.GetString(i);
                loads[rows.GetString(0)] = (S(1), S(2), S(3), S(4), S(5), S(6));
            }

        var owners = loads.Keys.ToArray();
        ILookup<string, (string Id, string? Name, int Sequence, string? Extra)> stopRows, shipments, events, notes;
        if (owners.Length == 0)
        {
            stopRows = shipments = events = notes = Array.Empty<(string, (string, string?, int, string?))>()
                .ToLookup(x => x.Item1, x => x.Item2);
        }
        else
        {
            stopRows = await Children(
                "select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id limit 101", owners);
            shipments = await Children("select id,load_id,name from shipments where load_id=any($1) order by id limit 101", owners);
            events = await Children("select id,load_id,name from tracking_events where load_id=any($1) order by id limit 101", owners);
            notes = await Children("select id,load_id,name from dispatch_notes where load_id=any($1) order by id limit 101", owners);
        }

        string[] Keys(IEnumerable<string?> v) => v.Where(x => x != null).Select(x => x!).Distinct().ToArray();
        var facilityNames = await Lookup("facilities", Keys(owners.SelectMany(o => stopRows[o].Select(s => s.Extra))));
        var preferences = await Lookup("preferences", Keys(loads.Values.Select(l => l.CustomerId)));
        var profiles = await Lookup("profiles", Keys(loads.Values.Select(l => l.CarrierId)));

        IReadOnlyList<Item> Items(IEnumerable<(string Id, string? Name, int Sequence, string? Extra)> rows) =>
            rows.OrderBy(r => r.Id, StringComparer.Ordinal).Select(r => new Item(r.Id, r.Name!)).ToArray();

        var documents = loads.OrderBy(p => p.Key, StringComparer.Ordinal).Select(pair =>
        {
            var l = pair.Value;
            return new Document(pair.Key, l.Reference!, l.Carrier, l.Customer, l.Type,
                l.CustomerId != null ? preferences.GetValueOrDefault(l.CustomerId) : null,
                l.CarrierId != null ? profiles.GetValueOrDefault(l.CarrierId) : null,
                stopRows[pair.Key].OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
                    .Select(s => new Visit(s.Id, s.Sequence, facilityNames.GetValueOrDefault(s.Extra!))).ToArray(),
                Items(shipments[pair.Key]), Items(events[pair.Key]), Items(notes[pair.Key]));
        }).ToArray();

        foreach (var target in targets)
        {
            bool Keep(string id) => target.Last == null || (target.Last.Length > 0 && string.CompareOrdinal(id, target.Last) <= 0);
            var mine = ids.Where(Keep).ToArray();
            if (mine.Length == 0)
                continue;
            var set = mine.ToHashSet();
            await Command("delete from documents where scope=$1 and root=any($2)", target.Scope, (object)mine)
                .ExecuteNonQueryAsync();
            var json = JsonSerializer.Serialize(documents.Where(d => set.Contains(d.Id)).ToArray());
            await Command("""
                insert into documents (scope,root,body)
                select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, target.Scope, json).ExecuteNonQueryAsync();
        }
    }
}
