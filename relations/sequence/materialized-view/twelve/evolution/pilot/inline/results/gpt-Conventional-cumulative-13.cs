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
        await using var command = Command("""
            select d.body from builds b
            left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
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
            case Stop or Shipment or TrackingEvent or EquipmentAssignment:
                var ids = LookupKeys(new object?[] { before, after }.OfType<object>().Select(Owner));
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = LookupKeys([(before as DispatchNote)?.ShipmentId, (after as DispatchNote)?.ShipmentId]);
                await RefreshOwners(scope, shipmentIds, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Facility f:
                await RefreshOwners(scope, f.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 and not s.cancelled
                    order by s.load_id limit $3
                    """);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select l.id from equipment e join loads l on l.equipment_id=e.id
                    where e.type_id=$1 and l.id>$2
                    union
                    select l.id from equipment e
                    join equipment_assignments a on a.equipment_id=e.id
                    join loads l on l.id=a.load_id
                    where e.type_id=$1 and a.load_id>$2
                    order by id limit $3
                    """);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from loads where equipment_id=$1 and id>$2
                    union
                    select l.id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id=$1 and a.load_id>$2
                    order by id limit $3
                    """);
                break;
            case Carrier c:
                await Direct("carrier_id", c.Id);
                break;
            case Customer c:
                await Direct("customer_id", c.Id);
                break;
            case AccountManager manager:
                await RefreshOwners(scope, manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                await RefreshAliasOwners(scope, before as FacilityAlias, after as FacilityAlias);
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

    static string? Owner(object row) => row switch
    {
        Stop s => s.Cancelled ? null : s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshAliasOwners(Guid scope, FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => new FacilityPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var matchedPairs = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (matchedPairs.Length == 0)
            return;

        await RefreshOwners(scope, JsonSerializer.Serialize(matchedPairs), """
            select distinct l.id
            from jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
            join customers c on c.id=pair."CustomerId"
            join loads l on l.customer_id=c.id
            where l.id>$2 and exists (
                select 1 from stops s
                where s.facility_id=pair."FacilityId" and s.load_id=l.id and not s.cancelled
            )
            order by l.id limit $3
            """);
    }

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

    Task<List<T>> RelatedRows<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read) =>
        keys.Length == 0 ? Task.FromResult(new List<T>()) : ReadRelatedRows(query, keys, read);

    async Task<List<T>> ReadRelatedRows<T>(string query, object key, Func<NpgsqlDataReader, T> read)
    {
        List<T> items = [];
        await using var command = Command(query, key);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (items.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            items.Add(read(rows));
        }
        return items;
    }

    readonly record struct FacilityPair(string CustomerId, string FacilityId);

    async Task<Dictionary<FacilityPair, string>> AliasNames(FacilityPair[] pairs)
    {
        if (pairs.Length == 0)
            return [];
        var aliases = await ReadRelatedRows("""
            select a.customer_id,a.facility_id,a.name
            from jsonb_to_recordset($1::jsonb) as pair("CustomerId" text, "FacilityId" text)
            join facility_aliases a on a.customer_id=pair."CustomerId" and a.facility_id=pair."FacilityId"
            limit 101
            """, JsonSerializer.Serialize(pairs),
            r => (Pair: new FacilityPair(r.GetString(0), r.GetString(1)), Name: r.GetString(2)));
        return aliases.ToDictionary(alias => alias.Pair, alias => alias.Name);
    }

    static string[] LookupKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = LookupKeys(keys);
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """;
        var loads = new List<Load>();
        await using (var command = Command(roots, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), rows[2] as string,
                    rows[3] as string, rows[4] as string));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await RelatedRows("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await RelatedRows($"""
                select load_id,id,name from {table} where load_id=any($1) order by id collate "C" limit 101
                """,
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var notes = (await RelatedRows("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1) limit 101
            """, shipments.SelectMany(group => group).Select(s => s.Id).ToArray(),
            r => (ShipmentId: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(n => n.ShipmentId, n => n.Value);
        var assignments = await RelatedRows("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var assignmentsByLoad = assignments.ToLookup(a => a.LoadId);
        var carriers = (await RelatedRows(
            "select id,name from carriers where id=any($1) limit 101",
            LookupKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var customers = (await RelatedRows(
            "select id,name,external_reference,manager_id from customers where id=any($1) limit 101",
            LookupKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var managers = (await RelatedRows(
            "select id,name from account_managers where id=any($1) limit 101",
            LookupKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1))))
            .ToDictionary(m => m.Id);
        var equipment = (await RelatedRows(
            "select id,type_id from equipment where id=any($1) limit 101",
            LookupKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id);
        var types = (await RelatedRows(
            "select id,name from equipment_types where id=any($1) limit 101",
            LookupKeys(equipment.Values.Select(e => e.TypeId)), r => new EquipmentType(r.GetString(0), r.GetString(1))))
            .ToDictionary(t => t.Id);
        string? TypeName(string? equipmentId) =>
            equipmentId is not null && equipment.TryGetValue(equipmentId, out var asset)
                ? types.GetValueOrDefault(asset.TypeId)?.Name
                : null;

        var facilities = await Names("facilities", stops.Select(s => s.FacilityId));
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);
        var stopsByLoad = stops.ToLookup(s => s.LoadId);
        var aliasPairs = from load in loads
                         where load.CustomerId is not null && customers.ContainsKey(load.CustomerId)
                         from stop in stopsByLoad[load.Id]
                         where facilities.ContainsKey(stop.FacilityId)
                         select new FacilityPair(load.CustomerId!, stop.FacilityId);
        var aliases = await AliasNames(aliasPairs.Distinct().ToArray());
        var documents = loads.Select(l =>
        {
            var carrier = l.CarrierId is null ? null : carriers.GetValueOrDefault(l.CarrierId);
            var customer = l.CustomerId is null ? null : customers.GetValueOrDefault(l.CustomerId);
            var manager = customer?.ManagerId is string managerId ? managers.GetValueOrDefault(managerId) : null;
            var visits = stopsByLoad[l.Id].Select(s =>
            {
                if (facilities.TryGetValue(s.FacilityId, out var facilityName) && customer is not null &&
                    aliases.TryGetValue(new FacilityPair(customer.Id, s.FacilityId), out var alias))
                    facilityName = alias;
                return new Visit(s.Id, s.Sequence, facilityName);
            }).ToArray();
            var additionalEquipment = assignmentsByLoad[l.Id]
                .Select(a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId))).ToArray();
            var loadNotes = shipments[l.Id].SelectMany(s => notes[s.Id])
                .OrderBy(n => n.Id, StringComparer.Ordinal).ToArray();
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                customer is null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier is null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits, shipments[l.Id].ToArray(), events[l.Id].ToArray(), loadNotes,
                customer?.ExternalReference, manager?.Name, additionalEquipment);
        });
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}
