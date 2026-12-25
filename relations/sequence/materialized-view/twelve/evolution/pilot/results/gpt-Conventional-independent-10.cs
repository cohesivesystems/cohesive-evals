using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size,
    NpgsqlDataSource operators) : ISearch
{
    readonly record struct AliasPair(string CustomerId, string FacilityId);

    const string RequestedAliasPairs =
        "jsonb_to_recordset($1::jsonb) as pair(customer_id text, facility_id text)";

    public async Task InitializeAsync()
    {
        await using var command = operators.CreateCommand("""
            create table if not exists public.builds(
                id uuid primary key default gen_random_uuid(), name text not null, last_root text);
            create unique index if not exists build_state on public.builds(name,(last_root is null));
            create table if not exists public.documents(
                scope uuid references public.builds on delete cascade, root text, body jsonb not null,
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

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        return body switch
        {
            null => throw new InvalidOperationException("No published view."),
            string json => JsonSerializer.Deserialize<Document>(json),
            _ => null
        };
    }

    public async Task BackfillAsync()
    {
        // An empty cursor precedes every legal Load ID. A null cursor marks publication.
        await using var start = Command("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id
            """, name);
        var scope = (Guid)(await start.ExecuteScalarAsync())!;
        while (true)
        {
            await using var page = await sql.BeginTransactionAsync();
            await using var resume = Command("""
                select last_root from builds where id=$1 and last_root is not null for update
                """, scope);
            if (await resume.ExecuteScalarAsync() is not string cursor)
                return;

            var ids = await Keys("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
            {
                await using var remove = Command("delete from builds where name=$1 and last_root is null", name);
                await remove.ExecuteNonQueryAsync();
                await using var publish = Command("update builds set last_root=null where id=$1", scope);
                await publish.ExecuteNonQueryAsync();
                await page.CommitAsync();
                return;
            }

            await Replace(scope, ids);
            await using var checkpoint = Command("update builds set last_root=$2 where id=$1", scope, ids[^1]);
            await checkpoint.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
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
            case FacilityAlias:
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id collate "C">$2 and l.id>$2 order by l.id limit $3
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

    async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => new AliasPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var existing = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (existing.Length == 0)
            return;

        await RefreshOwners(scope, SerializePairs(existing), $"""
            select distinct l.id from {RequestedAliasPairs}
            join customers c on c.id=pair.customer_id
            join stops s on s.facility_id=pair.facility_id and s.load_id collate "C">$2
            join loads l on l.id=s.load_id and l.customer_id=c.id
            where l.id>$2 order by l.id limit $3
            """);
    }

    static string SerializePairs(IEnumerable<AliasPair> pairs) =>
        JsonSerializer.Serialize(pairs.Select(pair => new
        {
            customer_id = pair.CustomerId,
            facility_id = pair.FacilityId
        }));

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadRows("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=ANY($1)
            """, r => new Load(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string, r[4] as string),
            false, (object)ids);

        var carriers = await SqlNames("carriers", loads.Select(l => l.CarrierId));
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, KeysFor(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var equipment = (await Read("""
            select id,type_id from equipment where id=any($1)
            """, KeysFor(loads.Select(l => l.EquipmentId)), r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id);
        var equipmentTypes = await SqlNames("equipment_types", equipment.Values.Select(e => e.TypeId));
        var managers = await SqlNames("account_managers", customers.Values.Select(c => c.ManagerId));

        var owners = loads.Select(l => l.Id).ToArray();
        var customerByLoad = loads.Where(l => l.CustomerId is not null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var visits = await ReadVisits(owners, customerByLoad);
        var shipments = await Items("shipments", owners);
        var events = await Items("tracking_events", owners);
        var notes = await Items("dispatch_notes", owners);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        var documents = loads.Select(l =>
        {
            var customer = Lookup(customers, l.CustomerId);
            var typeId = Lookup(equipment, l.EquipmentId)?.TypeId;
            return new Document(l.Id, l.Reference, Lookup(carriers, l.CarrierId), customer?.Name,
                Lookup(equipmentTypes, typeId), Lookup(preferences, customer?.Id), Lookup(profiles, l.CarrierId),
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
                customer?.ExternalReference, Lookup(managers, customer?.ManagerId));
        }).ToArray();
        await Save(scope, ids, documents);
    }

    static T? Lookup<T>(Dictionary<string, T> values, string? id) where T : class =>
        id is null ? null : values.GetValueOrDefault(id);

    async Task<Dictionary<string, string>> SqlNames(string table, IEnumerable<string?> keys) =>
        (await Read($"select id,name from {table} where id=any($1)", KeysFor(keys),
            r => new Item(r.GetString(0), r.GetString(1)))).ToDictionary(i => i.Id, i => i.Name);

    async Task<ILookup<string, Item>> Items(string table, string[] owners) =>
        (await Read($"""
            select load_id,id,name from {table} where load_id=ANY($1) order by id collate "C"
            """, owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
        .ToLookup(x => x.Owner, x => x.Value);

    async Task<ILookup<string, Visit>> ReadVisits(string[] owners, Dictionary<string, string> customerByLoad)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=ANY($1) order by sequence,id collate "C"
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var pairs = stops.Where(s => facilities.ContainsKey(s.FacilityId) && customerByLoad.ContainsKey(s.LoadId))
            .Select(s => new AliasPair(customerByLoad[s.LoadId], s.FacilityId)).Distinct().ToArray();
        Dictionary<AliasPair, string> aliases = [];
        if (pairs.Length > 0)
        {
            var rows = await ReadBounded($"""
                select a.customer_id,a.facility_id,a.name from facility_aliases a
                join {RequestedAliasPairs}
                    on pair.customer_id=a.customer_id and pair.facility_id=a.facility_id
                """, r => (Pair: new AliasPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
                SerializePairs(pairs));
            aliases = rows.ToDictionary(a => a.Pair, a => a.Name);
        }

        return stops.ToLookup(s => s.LoadId, s =>
        {
            var facilityName = facilities.GetValueOrDefault(s.FacilityId);
            if (customerByLoad.TryGetValue(s.LoadId, out var customerId)
                && aliases.TryGetValue(new AliasPair(customerId, s.FacilityId), out var alias))
                facilityName = alias;
            return new Visit(s.Id, s.Sequence, facilityName);
        });
    }

    async Task Save(Guid scope, string[] ids, Document[] documents)
    {
        var missing = ids.Except(documents.Select(d => d.Id)).ToArray();
        if (missing.Length > 0)
        {
            await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, missing);
            await delete.ExecuteNonQueryAsync();
        }
        if (documents.Length > 0)
        {
            await using var write = Command("""
                INSERT INTO documents (scope,root,body)
                select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                on conflict(scope,root) do update set body=excluded.body
                """, scope, JsonSerializer.Serialize(documents));
            await write.ExecuteNonQueryAsync();
        }
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    Task<string[]> Keys(string query, params object[] args) =>
        ReadRows(query, r => r.GetString(0), false, args);

    Task<T[]> Read<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map) =>
        keys.Length == 0 ? Task.FromResult(Array.Empty<T>()) : ReadBounded(query, map, (object)keys);

    Task<T[]> ReadBounded<T>(string query, Func<NpgsqlDataReader, T> map, params object[] args) =>
        ReadRows(query + " limit 101", map, true, args);

    async Task<T[]> ReadRows<T>(string query, Func<NpgsqlDataReader, T> map, bool bounded, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (bounded && result.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    static string[] KeysFor(IEnumerable<string?> keys) => keys.OfType<string>().Distinct().ToArray();

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = KeysFor(keys);
        if (ids.Length == 0) return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }
}
