using System.Text.Json;
using MongoDB.Driver;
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
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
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

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or DispatchNote:
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Equipment e:
                await Direct("equipment_id", e.Id);
                break;
            case Carrier c:
                await Direct("carrier_id", c.Id);
                break;
            case Customer c:
                await Direct("customer_id", c.Id);
                break;
            case AccountManager m:
                await RefreshOwners(scope, m.Id, """
                    select l.id from loads l join customers u on u.id=l.customer_id
                    where u.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                var pairs = new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToList();
                foreach (var (cid, fid) in pairs)
                {
                    if ((await Names("facilities", [fid])).Count == 0)
                        continue;
                    await RefreshOwners(scope, new[] { cid, fid }, """
                        select l.id from loads l join customers u on u.id=l.customer_id
                        where l.customer_id=($1::text[])[1] and l.id>$2
                          and exists(select 1 from stops s where s.load_id=l.id and s.facility_id=($1::text[])[2])
                        order by l.id limit $3
                        """);
                }
                break;
            case Profile profile:
                await RefreshOwners(scope, profile.Id, """
                    select id from loads where carrier_id=$1 and id>$2 order by id limit $3
                    """);
                break;
            case Preferences prefs:
                await RefreshOwners(scope, prefs.Id, """
                    select id from loads where customer_id=$1 and id>$2 order by id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();

        Task Direct(string column, string id) => RefreshOwners(scope, id,
            $"select id from loads where {column}=$1 and id>$2 order by id limit $3");
    }

    static string Owner(object row) => row switch
    {
        Stop s => s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        DispatchNote n => n.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshOwners(Guid scope, object key, string query)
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

    async Task<List<T>> Children<T>(string query, string[] owners, Func<NpgsqlDataReader, T> read)
    {
        List<T> items = [];
        if (owners.Length == 0)
            return items;
        await using var command = Command(query, (object)owners);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select l.id,l.reference,c.id,c.name,u.id,u.name,t.name,u.external_reference,m.name from loads l
            left join carriers c on c.id=l.carrier_id left join customers u on u.id=l.customer_id
            left join equipment e on e.id=l.equipment_id left join equipment_types t on t.id=e.type_id
            left join account_managers m on m.id=u.manager_id
            where l.id=any($1)
            """;
        var loads = new List<(string Id, string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? Type, string? CustRef, string? Manager)>();
        await using (var rows = await Command(roots, (object)ids).ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string,
                    rows[4] as string, rows[5] as string, rows[6] as string, rows[7] as string, rows[8] as string));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await Children("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1)
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await Children($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\" limit 101",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var notes = await ReadItems("dispatch_notes");
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Select(l => l.CarrierId));
        var customerOf = loads.Where(l => l.Customer != null).ToDictionary(l => l.Id, l => l.CustomerId!);
        var wanted = stops.Where(s => customerOf.ContainsKey(s.LoadId) && facilities.ContainsKey(s.FacilityId))
            .Select(s => (C: customerOf[s.LoadId], F: s.FacilityId)).Distinct().ToArray();
        var aliases = new Dictionary<(string, string), string>();
        if (wanted.Length > 0)
        {
            await using var ac = Command("""
                select customer_id,facility_id,name from facility_aliases
                where (customer_id,facility_id) in (select * from unnest($1::text[],$2::text[])) limit 101
                """, (object)wanted.Select(w => w.C).ToArray(), (object)wanted.Select(w => w.F).ToArray());
            await using var ar = await ac.ExecuteReaderAsync();
            while (await ar.ReadAsync())
            {
                if (aliases.Count == 100)
                    throw new InvalidOperationException("Exceeded source row limit.");
                aliases[(ar.GetString(0), ar.GetString(1))] = ar.GetString(2);
            }
        }
        string? VisitName(Stop s) =>
            !facilities.TryGetValue(s.FacilityId, out var fn) ? null
            : customerOf.TryGetValue(s.LoadId, out var cu) && aliases.TryGetValue((cu, s.FacilityId), out var al) ? al : fn;
        var visits = stops.ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, VisitName(s)));
        var documents = loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer, l.Type,
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(), l.CustRef, l.Manager));
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
