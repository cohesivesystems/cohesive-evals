using System.Text.Json;
using MongoDB.Driver;
using Npgsql;
using static SearchStore;

public sealed class Search : ISearch
{
    readonly SearchStore store;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        store = new SearchStore(sql, db, name, size, "search");
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync(Replace);
    public Task<Document?> GetAsync(string id) => store.GetAsync<Document>(id);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await store.BeginTransactionAsync();
        var scope = await store.Published();

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or EquipmentAssignment:
                var ids = LookupKeys(new object?[] { before, after }.OfType<object>().Select(Owner));
                foreach (var batch in ids.Chunk(store.PageSize))
                    await Replace(scope, batch);
                break;
            case DispatchNote:
                var shipmentIds = LookupKeys([(before as DispatchNote)?.ShipmentId, (after as DispatchNote)?.ShipmentId]);
                await store.RefreshOwners(scope, Replace, shipmentIds, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Facility f:
                await store.RefreshOwners(scope, Replace, f.Id, SearchStore.FacilityOwners);
                break;
            case EquipmentType t:
                await store.RefreshOwners(scope, Replace, t.Id, """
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
                await store.RefreshOwners(scope, Replace, e.Id, """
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
                await store.RefreshOwners(scope, Replace, c.Id, SearchStore.CustomerOwners);
                break;
            case AccountManager manager:
                await store.RefreshOwners(scope, Replace, manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case FacilityAlias:
                await store.RefreshAliasOwners(scope, Replace, before as FacilityAlias, after as FacilityAlias);
                break;
            case Profile profile:
                await store.RefreshOwners(scope, Replace, profile.Id, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences prefs:
                await store.RefreshOwners(scope, Replace, prefs.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();

        Task Direct(string column, string id) => store.RefreshOwners(scope, Replace, id,
            $"select id from loads where {column}=$1 and id>$2 order by id limit $3");
    }

    static string? Owner(object row) => row switch
    {
        Stop s => ActiveStopOwner(s),
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """;
        var loads = new List<Load>();
        await using (var command = store.Command(roots, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1), rows[2] as string,
                    rows[3] as string, rows[4] as string));

        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await store.ReadStops(owners);
        async Task<ILookup<string, Item>> ReadItems(string table) =>
            (await store.RelatedRows($"""
                select load_id,id,name from {table} where load_id=any($1) order by id collate "C" limit 101
                """,
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await ReadItems("shipments");
        var events = await ReadItems("tracking_events");
        var notes = (await store.RelatedRows("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1) limit 101
            """, shipments.SelectMany(group => group).Select(s => s.Id).ToArray(),
            r => (ShipmentId: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(n => n.ShipmentId, n => n.Value);
        var assignments = await store.RelatedRows("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            order by id collate "C" limit 101
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var assignmentsByLoad = assignments.ToLookup(a => a.LoadId);
        var carriers = (await store.RelatedRows(
            "select id,name from carriers where id=any($1) limit 101",
            LookupKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var customers = (await store.RelatedRows(
            "select id,name,external_reference,manager_id from customers where id=any($1) limit 101",
            LookupKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var managers = (await store.RelatedRows(
            "select id,name from account_managers where id=any($1) limit 101",
            LookupKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1))))
            .ToDictionary(m => m.Id);
        var equipment = (await store.RelatedRows(
            "select id,type_id from equipment where id=any($1) limit 101",
            LookupKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id);
        var types = (await store.RelatedRows(
            "select id,name from equipment_types where id=any($1) limit 101",
            LookupKeys(equipment.Values.Select(e => e.TypeId)), r => new EquipmentType(r.GetString(0), r.GetString(1))))
            .ToDictionary(t => t.Id);
        string? TypeName(string? equipmentId) =>
            equipmentId is not null && equipment.TryGetValue(equipmentId, out var asset)
                ? types.GetValueOrDefault(asset.TypeId)?.Name
                : null;

        var preferences = await store.Names("preferences", customers.Keys);
        var profiles = await store.Names("profiles", carriers.Keys);
        var visits = await store.ReadVisits(stops, loads.Select(load =>
            (load.Id, MatchedCustomer(load.CustomerId)?.Id)));

        Customer? MatchedCustomer(string? id) => id is null ? null : customers.GetValueOrDefault(id);

        var documents = loads.Select(l =>
        {
            var carrier = l.CarrierId is null ? null : carriers.GetValueOrDefault(l.CarrierId);
            var customer = MatchedCustomer(l.CustomerId);
            var manager = customer?.ManagerId is string managerId ? managers.GetValueOrDefault(managerId) : null;
            var additionalEquipment = assignmentsByLoad[l.Id]
                .Select(a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId))).ToArray();
            var loadNotes = shipments[l.Id].SelectMany(s => notes[s.Id])
                .OrderBy(n => n.Id, StringComparer.Ordinal).ToArray();
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                customer is null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier is null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[l.Id], shipments[l.Id].ToArray(), events[l.Id].ToArray(), loadNotes,
                customer?.ExternalReference, manager?.Name, additionalEquipment);
        });
        await store.Write(scope, ids, documents);
    }
}

public sealed class RouteSearch
{
    readonly SearchStore store;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        store = new SearchStore(sql, db, name, size, "route");
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync(Replace);
    public Task<RouteDocument?> GetAsync(string id) => store.GetAsync<RouteDocument>(id);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var image = after ?? before;
        if (image is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var change = await store.BeginTransactionAsync();
        var scope = await store.Published();
        switch (image)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer customer:
                await store.RefreshOwners(scope, Replace, customer.Id, CustomerOwners);
                break;
            case Stop:
                var owners = LookupKeys([ActiveStopOwner(before as Stop), ActiveStopOwner(after as Stop)]);
                foreach (var batch in owners.Chunk(store.PageSize))
                    await Replace(scope, batch);
                break;
            case Facility facility:
                await store.RefreshOwners(scope, Replace, facility.Id, FacilityOwners);
                break;
            case FacilityAlias:
                await store.RefreshAliasOwners(scope, Replace, before as FacilityAlias, after as FacilityAlias);
                break;
        }
        await change.CommitAsync();
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId)>();
        await using (var command = store.Command(
            "select id,reference,customer_id from loads where id=any($1)", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string));

        var stops = await store.ReadStops(loads.Select(load => load.Id).ToArray());
        var customers = (await store.RelatedRows(
            "select id,name from customers where id=any($1) limit 101",
            LookupKeys(loads.Select(load => load.CustomerId)),
            row => new Customer(row.GetString(0), row.GetString(1))))
            .ToDictionary(customer => customer.Id);

        Customer? MatchedCustomer(string? id) => id is null ? null : customers.GetValueOrDefault(id);
        var visits = await store.ReadVisits(stops, loads.Select(load =>
            (load.Id, MatchedCustomer(load.CustomerId)?.Id)));
        var documents = loads.Select(load => new RouteDocument(load.Id, load.Reference,
            MatchedCustomer(load.CustomerId)?.Name, visits[load.Id]));
        await store.Write(scope, ids, documents);
    }
}

internal sealed class SearchStore(NpgsqlConnection sql, IMongoDatabase db, string name, int size, string output)
{
    internal int PageSize => size;

    internal const string CustomerOwners = """
        select id from loads where customer_id=$1 and id>$2 order by id limit $3
        """;

    internal const string FacilityOwners = """
        select distinct s.load_id from stops s join loads l on l.id=s.load_id
        where s.facility_id=$1 and s.load_id>$2 and not s.cancelled
        order by s.load_id limit $3
        """;

    internal static string? ActiveStopOwner(Stop? stop) =>
        stop is { Cancelled: false } ? stop.LoadId : null;

    internal ValueTask<NpgsqlTransaction> BeginTransactionAsync() => sql.BeginTransactionAsync();

    internal NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    internal async Task InitializeAsync()
    {
        await using var command = Command("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text,
            output text not null default 'search');
        create unique index if not exists build_state on builds(name,output,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);
        await command.ExecuteNonQueryAsync();
    }

    internal async Task<Guid> Published()
    {
        await using var command = Command(
            "select id from builds where name=$1 and last_root is null and output=$2", name, output);
        return await command.ExecuteScalarAsync() is Guid id
            ? id
            : throw new InvalidOperationException("No published view.");
    }

    internal async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b
            left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null and b.output=$3
            """, name, id, output);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return row.IsDBNull(0) ? null : JsonSerializer.Deserialize<T>(row.GetString(0));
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

    internal async Task BackfillAsync(Func<Guid, string[], Task> replace)
    {
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
        await using var start = Command("""
            insert into builds(name,last_root,output) values($1,'',$2)
            on conflict(name,output,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name, output);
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
            await replace(scope, ids);
            cursor = ids[^1];
            await using var checkpoint = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await checkpoint.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var retire = Command(
            "delete from builds where name=$1 and last_root is null and output=$2", name, output);
        await retire.ExecuteNonQueryAsync();
        await using var publishBuild = Command("update builds set last_root=null where id=$1", scope);
        await publishBuild.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    internal async Task RefreshAliasOwners(Guid scope, Func<Guid, string[], Task> replace,
        FacilityAlias? before, FacilityAlias? after)
    {
        var pairs = new[] { before, after }.OfType<FacilityAlias>()
            .Select(alias => new FacilityPair(alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(pair => pair.FacilityId));
        var matchedPairs = pairs.Where(pair => facilities.ContainsKey(pair.FacilityId)).ToArray();
        if (matchedPairs.Length == 0)
            return;

        await RefreshOwners(scope, replace, JsonSerializer.Serialize(matchedPairs), """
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

    internal async Task RefreshOwners(Guid scope, Func<Guid, string[], Task> replace, object key, string query)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, key, cursor, size);
            if (ids.Length == 0)
                return;
            await replace(scope, ids);
            cursor = ids[^1];
        }
    }

    internal Task<List<T>> RelatedRows<T>(string query, string[] keys, Func<NpgsqlDataReader, T> read) =>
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

    internal static string[] LookupKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    internal async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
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

    internal Task<List<Stop>> ReadStops(string[] owners) =>
        RelatedRows("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled
            order by sequence,id limit 101
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));

    internal async Task<Dictionary<string, Visit[]>> ReadVisits(
        List<Stop> stops, IEnumerable<(string Id, string? CustomerId)> loads)
    {
        var facilities = await Names("facilities", stops.Select(stop => stop.FacilityId));
        var stopsByLoad = stops.ToLookup(stop => stop.LoadId);
        var aliasPairs = from load in loads
                         where load.CustomerId is not null
                         from stop in stopsByLoad[load.Id]
                         where facilities.ContainsKey(stop.FacilityId)
                         select new FacilityPair(load.CustomerId!, stop.FacilityId);
        var aliases = await AliasNames(aliasPairs.Distinct().ToArray());
        return loads.ToDictionary(load => load.Id, load => stopsByLoad[load.Id].Select(stop =>
        {
            if (facilities.TryGetValue(stop.FacilityId, out var facilityName) &&
                load.CustomerId is not null &&
                aliases.TryGetValue(new FacilityPair(load.CustomerId, stop.FacilityId), out var alias))
                facilityName = alias;
            return new Visit(stop.Id, stop.Sequence, facilityName);
        }).ToArray());
    }

    internal async Task Write<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
    }
}
