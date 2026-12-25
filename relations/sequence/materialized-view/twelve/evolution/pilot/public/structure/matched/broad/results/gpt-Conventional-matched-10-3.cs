using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }
}


public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize)
    : Inputs(connection, database, pageSize) where TResult : class
{
    private sealed record AliasPair(string CustomerId, string FacilityId);

    public async Task InitializeAsync()
    {
        await using var command = Command("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);
        await command.ExecuteNonQueryAsync();
    }

    async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id : throw new InvalidOperationException("No published view.");
    }

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var rows = await command.ExecuteReaderAsync();
        if (!await rows.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return rows.IsDBNull(0) ? null : JsonSerializer.Deserialize<TResult>(rows.GetString(0));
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
            await using var checkpoint = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await checkpoint.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var retire = Command("delete from builds where name=$1 and last_root is null", name);
        await retire.ExecuteNonQueryAsync();
        await using var activate = Command("update builds set last_root=null where id=$1", scope);
        await activate.ExecuteNonQueryAsync();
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
            case Shipment or TrackingEvent or Stop or DispatchNote:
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
            case FacilityAlias:
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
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
            case AccountManager m:
                await RefreshOwners(scope, m.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Carrier c:
                await Direct("carrier_id", c.Id);
                break;
            case Customer c:
                await Direct("customer_id", c.Id);
                break;
            case Profile profile:
                await RefreshOwners(scope, profile.Id, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences prefs:
                await RefreshOwners(scope, prefs.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();

        Task Direct(string column, string id) => RefreshOwners(scope, id,
            $"select id from loads where {column}=$1 and id>$2 order by id limit $3");
    }

    async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(a => new AliasPair(a.CustomerId, a.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
        var existingPairs = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
        if (existingPairs.Length == 0)
            return;

        await RefreshOwners(scope, JsonSerializer.Serialize(existingPairs), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            join stops s on s.load_id=l.id and s.facility_id=pair."FacilityId"
            where l.id>$2 order by l.id limit $3
            """);
    }

    static string Owner(object row) => row switch
    {
        Stop s => s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        DispatchNote n => n.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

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

    async Task Replace(Guid scope, string[] ids)
    {
        var roots = new List<Load>();
        await using var command = Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                roots.Add(new Load(rows.GetString(0), rows.GetString(1),
                    rows[2] as string, rows[3] as string, rows[4] as string));
        }
        var equipment = (await Read("select id,type_id from equipment where id=any($1)",
            roots.Select(l => l.EquipmentId).OfType<string>().Distinct().ToArray(),
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var equipmentTypes = (await Read("select id,name from equipment_types where id=any($1)",
            equipment.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id);
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            roots.Select(l => l.CarrierId).OfType<string>().Distinct().ToArray(),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            roots.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string))).ToDictionary(c => c.Id);
        var loads = roots.Select(l => (Root: l,
            Carrier: l.CarrierId == null ? null : carriers.GetValueOrDefault(l.CarrierId),
            Customer: l.CustomerId == null ? null : customers.GetValueOrDefault(l.CustomerId)))
            .ToArray();
        var owners = loads.Select(l => l.Root.Id).ToArray();
        var managerNames = (await Read("""
            select id,name from account_managers where id=any($1)
            """, customers.Values.Select(c => c.ManagerId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var visits = await ReadVisits(owners, loads.Where(l => l.Customer != null)
            .ToDictionary(l => l.Root.Id, l => l.Customer!.Id));
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"""
                select load_id,id,name from {table} where load_id=any($1) order by id collate "C"
                """, owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = await Items("dispatch_notes");
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        await Save(scope, ids, loads.Select(l =>
        {
            var root = l.Root;
            var type = root.EquipmentId is string equipmentId && equipment.TryGetValue(equipmentId, out var match)
                ? equipmentTypes.GetValueOrDefault(match.TypeId)?.Name : null;
            return new Document(root.Id, root.Reference, l.Carrier?.Name, l.Customer?.Name, type,
                l.Customer == null ? null : preferences.GetValueOrDefault(l.Customer.Id),
                l.Carrier == null ? null : profiles.GetValueOrDefault(l.Carrier.Id),
                visits[root.Id].ToArray(), shipments[root.Id].ToArray(), events[root.Id].ToArray(),
                notes[root.Id].ToArray(), l.Customer?.ExternalReference,
                l.Customer?.ManagerId is string managerId ? managerNames.GetValueOrDefault(managerId) : null);
        }));
    }

    async Task<ILookup<string, Visit>> ReadVisits(string[] owners, Dictionary<string, string> customerByLoad)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id collate "C"
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var pairsByStop = new Dictionary<string, AliasPair>();
        foreach (var stop in stops)
        {
            if (facilities.ContainsKey(stop.FacilityId) && customerByLoad.TryGetValue(stop.LoadId, out var customerId))
                pairsByStop.Add(stop.Id, new AliasPair(customerId, stop.FacilityId));
        }

        var pairs = pairsByStop.Values.Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name
            from facility_aliases a
            join unnest($1::text[], $2::text[]) as pair(customer_id,facility_id)
                on a.customer_id=pair.customer_id and a.facility_id=pair.facility_id
            """, pairs.Select(p => p.CustomerId).ToArray(),
            r => (Pair: new AliasPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.FacilityId).ToArray())).ToDictionary(a => a.Pair, a => a.Name);

        return stops.ToLookup(s => s.LoadId, s =>
        {
            var facilityName = pairsByStop.TryGetValue(s.Id, out var pair) && aliases.TryGetValue(pair, out var alias)
                ? alias : facilities.GetValueOrDefault(s.FacilityId);
            return new Visit(s.Id, s.Sequence, facilityName);
        });
    }

    async Task Save<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
    }
}

public abstract class Inputs(NpgsqlConnection connection, IMongoDatabase database, int pageSize)
{
    protected readonly NpgsqlConnection sql = connection;
    protected readonly IMongoDatabase db = database;
    protected readonly int size = pageSize;

    protected NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    protected async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    protected async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map, params object[] extra)
    {
        if (keys.Count == 0) return [];
        await using var command = Command(query + " limit 101", [keys.ToArray(), .. extra]);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (result.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

}
