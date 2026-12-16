using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class => ApplyChange(before, after);

    protected override async Task RefreshOther(object? before, object? after, Func<string[], Task> refresh)
    {
        switch (after ?? before)
        {
            case Shipment:
                await RefreshRoots(new[] { before, after }.OfType<Shipment>().Select(s => s.LoadId), refresh);
                break;
            case TrackingEvent:
                await RefreshRoots(new[] { before, after }.OfType<TrackingEvent>().Select(e => e.LoadId), refresh);
                break;
            case EquipmentAssignment:
                await RefreshRoots(new[] { before, after }.OfType<EquipmentAssignment>().Select(a => a.LoadId), refresh);
                break;
            case Carrier carrier:
                await RefreshOwners("""
                    select id from public.loads where carrier_id=$1 and id>$2 order by id limit $3
                    """, carrier.Id, refresh);
                break;
            case AccountManager manager:
                await RefreshOwners("""
                    select l.id from public.customers c join public.loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """, manager.Id, refresh);
                break;
            case Profile profile:
                await RefreshOwners("""
                    select l.id from public.carriers c join public.loads l on l.carrier_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, profile.Id, refresh);
                break;
            case Preferences preferences:
                await RefreshOwners("""
                    select l.id from public.customers c join public.loads l on l.customer_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, preferences.Id, refresh);
                break;
            case Equipment equipment:
                await RefreshEquipmentOwners("select $1::text", equipment.Id, refresh);
                break;
            case EquipmentType type:
                await RefreshEquipmentOwners("select id from public.equipment where type_id=$1", type.Id, refresh);
                break;
            case DispatchNote:
                var shipments = new[] { before, after }.OfType<DispatchNote>()
                    .Select(n => n.ShipmentId).Distinct().ToArray();
                await RefreshOwners("""
                    select distinct l.id from public.shipments s join public.loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """, shipments, refresh);
                break;
            default:
                await base.RefreshOther(before, after, refresh);
                break;
        }
    }

    Task RefreshEquipmentOwners(string units, string key, Func<string[], Task> refresh) =>
        RefreshOwners($"""
            with units(id) as ({units})
            select id from (
                select id from public.loads where equipment_id in (select id from units) and id>$2
                union
                select l.id from public.equipment_assignments a join public.loads l on l.id=a.load_id
                where a.equipment_id in (select id from units) and l.id>$2
            ) owners order by id limit $3
            """, key, refresh);

    protected override async Task<Document[]> ReadDocuments(string[] ids)
    {
        var loads = await ReadLoads("""
            select id,reference,carrier_id,customer_id,equipment_id from public.loads where id=any($1)
            """, ids, r => new Load(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string, r[4] as string));
        var owners = loads.Select(l => l.Id).ToArray();
        var carriers = (await Read("select id,name from public.carriers where id=any($1)",
            DistinctKeys(loads.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await Read("""
            select id,name,external_reference,manager_id from public.customers where id=any($1)
            """, DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string))).ToDictionary(c => c.Id);
        var managers = (await Read("select id,name from public.account_managers where id=any($1)",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id);
        var matchedCustomers = loads.ToDictionary(l => l.Id, l => Match(customers, l.CustomerId)?.Id);
        var visits = await ReadVisits(owners, matchedCustomers);

        var assignments = await Read("""
            select id,load_id,equipment_id from public.equipment_assignments where load_id=any($1)
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var equipment = (await Read("select id,type_id from public.equipment where id=any($1)",
            DistinctKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from public.equipment_types where id=any($1)",
            DistinctKeys(equipment.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id);
        string? TypeName(string? id) => Match(types, Match(equipment, id)?.TypeId)?.Name;
        var additional = assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
            .ToLookup(a => a.LoadId, a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)));

        var shipmentRows = await ReadItems("shipments", "load_id", owners);
        var shipmentOwners = shipmentRows.ToDictionary(x => x.Value.Id, x => x.Owner);
        var shipments = shipmentRows.ToLookup(x => x.Owner, x => x.Value);
        var events = (await ReadItems("tracking_events", "load_id", owners))
            .ToLookup(x => x.Owner, x => x.Value);
        var notes = (await ReadItems("dispatch_notes", "shipment_id", shipmentOwners.Keys.ToArray()))
            .ToLookup(x => shipmentOwners[x.Owner], x => x.Value);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        return loads.Select(load =>
        {
            var customer = Match(customers, load.CustomerId);
            var carrier = Match(carriers, load.CarrierId);
            return new Document(load.Id, load.Reference, carrier?.Name, customer?.Name,
                TypeName(load.EquipmentId), Match(preferences, customer?.Id), Match(profiles, carrier?.Id),
                visits[load.Id].ToArray(), shipments[load.Id].ToArray(), events[load.Id].ToArray(),
                notes[load.Id].ToArray(), customer?.ExternalReference, Match(managers, customer?.ManagerId)?.Name,
                additional[load.Id].ToArray());
        }).ToArray();
    }

    async Task<(string Owner, Item Value)[]> ReadItems(string table, string ownerColumn, string[] owners) =>
        (await Read($"select {ownerColumn},id,name from public.{table} where {ownerColumn}=any($1)",
            owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .OrderBy(x => x.Value.Id, StringComparer.Ordinal).ToArray();
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        (after ?? before) is Load or Customer or Stop or Facility or FacilityAlias
            ? ApplyChange(before, after)
            : Task.CompletedTask;

    protected override async Task<RouteDocument[]> ReadDocuments(string[] ids)
    {
        var loads = await ReadLoads("select id,reference,customer_id from public.loads where id=any($1)",
            ids, r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string));
        var customers = (await Read("select id,name from public.customers where id=any($1)",
            DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var matchedCustomers = loads.ToDictionary(l => l.Id, l => Match(customers, l.CustomerId)?.Id);
        var visits = await ReadVisits(loads.Select(l => l.Id).ToArray(), matchedCustomers);
        return loads.Select(l => new RouteDocument(l.Id, l.Reference, Match(customers, l.CustomerId)?.Name,
            visits[l.Id].ToArray())).ToArray();
    }
}

public abstract class Store<TResult>(
    NpgsqlConnection sql, IMongoDatabase db, string name, int size) where TResult : class
{
    public async Task InitializeAsync()
    {
        await Execute("""
            create table if not exists public.builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
            create unique index if not exists build_state on public.builds(name,(last_root is null));
            create table if not exists public.documents(
                scope uuid references public.builds on delete cascade, root text collate "C",
                body jsonb not null, primary key(scope,root));
            """);
    }

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from public.builds b left join public.documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw new InvalidOperationException("No published view.");
        return body is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
    }

    public async Task BackfillAsync()
    {
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
        await using var start = Command("""
            insert into public.builds(name,last_root) values($1,'')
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
            var ids = await Rows("select id from public.loads where id>$1 order by id limit $2",
                r => r.GetString(0), cursor, size);
            if (ids.Length == 0)
                break;
            await using var page = await sql.BeginTransactionAsync();
            await Replace(scope, ids);
            cursor = ids[^1];
            await Execute("update public.builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from public.builds where name=$1 and last_root is null", name);
        await Execute("update public.builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    protected async Task ApplyChange(object? before, object? after)
    {
        await using var change = await sql.BeginTransactionAsync();
        await using var published = Command("select id from public.builds where name=$1 and last_root is null", name);
        if (await published.ExecuteScalarAsync() is not Guid scope)
            throw new InvalidOperationException("No published view.");

        Task Refresh(string[] ids) => Replace(scope, ids);
        switch (after ?? before)
        {
            case Load load:
                await Refresh([load.Id]);
                break;
            case Customer customer:
                await RefreshOwners("""
                    select id from public.loads where customer_id=$1 and id>$2 order by id limit $3
                    """, customer.Id, Refresh);
                break;
            case Stop:
                await RefreshRoots(new[] { before, after }.OfType<Stop>()
                    .Where(s => !s.Cancelled).Select(s => s.LoadId), Refresh);
                break;
            case Facility facility:
                await RefreshOwners("""
                    select distinct l.id from public.stops s join public.loads l on l.id=s.load_id
                    where s.facility_id=$1 and not s.cancelled and l.id>$2 order by l.id limit $3
                    """, facility.Id, Refresh);
                break;
            case FacilityAlias:
                await RefreshAliasOwners(new[] { before, after }.OfType<FacilityAlias>(), Refresh);
                break;
            default:
                await RefreshOther(before, after, Refresh);
                break;
        }
        await change.CommitAsync();
    }

    protected virtual Task RefreshOther(object? before, object? after, Func<string[], Task> refresh) =>
        throw new ArgumentException("Unsupported change.");

    async Task RefreshAliasOwners(IEnumerable<FacilityAlias> aliases, Func<string[], Task> refresh)
    {
        var pairs = aliases.Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
        var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
        var matched = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
        if (matched.Length == 0)
            return;

        await RefreshOwners("""
            select distinct l.id
            from unnest($1::text[], $4::text[]) p(customer_id,facility_id)
            join public.customers c on c.id=p.customer_id
            join public.loads l on l.customer_id=c.id
            join public.stops s on s.load_id=l.id and s.facility_id=p.facility_id
            where not s.cancelled and l.id>$2 order by l.id limit $3
            """, matched.Select(p => p.CustomerId).ToArray(), refresh,
            (object)matched.Select(p => p.FacilityId).ToArray());
    }

    protected async Task RefreshRoots(IEnumerable<string> roots, Func<string[], Task> refresh)
    {
        foreach (var page in roots.Distinct().Order(StringComparer.Ordinal).Chunk(size))
            await refresh(page);
    }

    protected async Task RefreshOwners(string query, object key, Func<string[], Task> refresh, params object[] extra)
    {
        var cursor = "";
        while (true)
        {
            var page = await Rows(query, r => r.GetString(0), [key, cursor, size, .. extra]);
            if (page.Length == 0)
                return;
            await refresh(page);
            cursor = page[^1];
        }
    }

    protected abstract Task<TResult[]> ReadDocuments(string[] ids);

    async Task Replace(Guid scope, string[] ids)
    {
        var documents = await ReadDocuments(ids);
        await Execute("delete from public.documents where scope=$1 and root=any($2)", scope, ids);
        await Execute("""
            insert into documents (scope,root,body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
    }

    protected async Task<ILookup<string, Visit>> ReadVisits(string[] owners,
        Dictionary<string, string?> customersByOwner)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from public.stops where load_id=any($1) and not cancelled
            """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));
        var names = await Names("facilities", stops.Select(s => s.FacilityId));
        var pairs = stops.Where(s => customersByOwner[s.LoadId] != null && names.ContainsKey(s.FacilityId))
            .Select(s => (Customer: customersByOwner[s.LoadId]!, Facility: s.FacilityId)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from public.facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);

        return stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence,
                customersByOwner[s.LoadId] is string customer &&
                aliases.TryGetValue((customer, s.FacilityId), out var alias)
                    ? alias : names.GetValueOrDefault(s.FacilityId)));
    }

    protected static string[] DistinctKeys(IEnumerable<string?> keys) => keys.OfType<string>().Distinct().ToArray();

    protected static T? Match<T>(Dictionary<string, T> rows, string? id) where T : class =>
        id == null ? null : rows.GetValueOrDefault(id);

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    protected Task<T[]> ReadLoads<T>(string query, string[] ids, Func<NpgsqlDataReader, T> map) =>
        Rows(query, map, (object)ids);

    protected async Task<T[]> Read<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map, params object[] extra)
    {
        if (keys.Length == 0)
            return [];
        var rows = await Rows(query + " limit 101", map, [keys, .. extra]);
        if (rows.Length > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows;
    }

    async Task<T[]> Rows<T>(string query, Func<NpgsqlDataReader, T> map, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        var result = new List<T>();
        while (await rows.ReadAsync())
            result.Add(map(rows));
        return result.ToArray();
    }

    async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
    }

    NpgsqlCommand Command(string query, params object[] args)
    {
        var command = new NpgsqlCommand(query, sql);
        foreach (var value in args)
            command.Parameters.AddWithValue(value);
        return command;
    }
}
