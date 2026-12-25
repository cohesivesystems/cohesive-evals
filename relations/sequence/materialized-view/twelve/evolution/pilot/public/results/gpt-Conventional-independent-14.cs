using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : SearchStore<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override async Task RefreshChange(object? before, object? after, Func<string[], Task> refresh)
    {
        if (await RefreshRouteChange(before, after, refresh))
            return;

        switch (after ?? before)
        {
            case Shipment or TrackingEvent or EquipmentAssignment:
                await RefreshBatches(new[] { before, after }.OfType<object>().Select(row => row switch
                {
                    Shipment shipment => shipment.LoadId,
                    TrackingEvent tracking => tracking.LoadId,
                    EquipmentAssignment assignment => assignment.LoadId,
                    _ => throw new ArgumentException("Expected a child record.")
                }), refresh);
                break;
            case DispatchNote:
                await RefreshOwners(new[] { before, after }.OfType<DispatchNote>()
                    .Select(note => note.ShipmentId).Distinct(StringComparer.Ordinal).ToArray(), """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2
                    order by l.id limit $3
                    """, refresh);
                break;
            case AccountManager manager:
                await RefreshOwners(manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """, refresh);
                break;
            case Carrier carrier:
                await RefreshOwners(carrier.Id, """
                    select id from loads where carrier_id=$1 and id>$2 order by id limit $3
                    """, refresh);
                break;
            case Profile profile:
                await RefreshOwners(profile.Id, """
                    select l.id from carriers c join loads l on l.carrier_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, refresh);
                break;
            case Preferences preferences:
                await RefreshOwners(preferences.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, refresh);
                break;
            case Equipment equipment:
                await RefreshEquipment("select $1::text", equipment.Id, refresh);
                break;
            case EquipmentType type:
                await RefreshEquipment("select id from equipment where type_id=$1", type.Id, refresh);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
    }

    Task RefreshEquipment(string unitKeys, string key, Func<string[], Task> refresh) =>
        RefreshOwners(key, $"""
            select root from (
                select id as root from loads where equipment_id in ({unitKeys}) and id>$2
                union
                select l.id from equipment_assignments a join loads l on l.id=a.load_id
                where a.equipment_id in ({unitKeys}) and l.id>$2
            ) owners order by root limit $3
            """, refresh);

    protected override async Task<Document[]> ReadDocuments(string[] ids)
    {
        var loads = await Query("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, row => new Load(row.GetString(0), row.GetString(1), row[2] as string,
                row[3] as string, row[4] as string), (object)ids);
        if (loads.Length == 0)
            return [];

        var owners = loads.Select(load => load.Id).ToArray();
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctKeys(loads.Select(load => load.CustomerId)),
            row => new Customer(row.GetString(0), row.GetString(1), row[2] as string, row[3] as string)))
            .ToDictionary(customer => customer.Id, StringComparer.Ordinal);
        var carriers = (await Read("""
            select id,name from carriers where id=any($1)
            """, DistinctKeys(loads.Select(load => load.CarrierId)),
            row => new Carrier(row.GetString(0), row.GetString(1))))
            .ToDictionary(carrier => carrier.Id, StringComparer.Ordinal);
        var managers = (await Read("""
            select id,name from account_managers where id=any($1)
            """, DistinctKeys(customers.Values.Select(customer => customer.ManagerId)), ReadItem))
            .ToDictionary(item => item.Id, item => item.Name, StringComparer.Ordinal);

        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) order by id
            """, owners, row => new EquipmentAssignment(row.GetString(0), row.GetString(1), row.GetString(2)));
        var units = (await Read("""
            select id,type_id from equipment where id=any($1)
            """, DistinctKeys(loads.Select(load => load.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            row => new Equipment(row.GetString(0), row.GetString(1))))
            .ToDictionary(unit => unit.Id, StringComparer.Ordinal);
        var types = (await Read("""
            select id,name from equipment_types where id=any($1)
            """, DistinctKeys(units.Values.Select(unit => unit.TypeId)), ReadItem))
            .ToDictionary(item => item.Id, item => item.Name, StringComparer.Ordinal);
        string? TypeName(string? id) => id != null && units.TryGetValue(id, out var unit)
            ? types.GetValueOrDefault(unit.TypeId) : null;

        var extra = assignments.ToLookup(a => a.LoadId,
            a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)), StringComparer.Ordinal);
        var visits = await ReadVisits(owners, loads.Where(load => load.CustomerId != null &&
            customers.ContainsKey(load.CustomerId)).ToDictionary(load => load.Id, load => load.CustomerId!,
            StringComparer.Ordinal));
        var shipmentRows = await Read("""
            select id,load_id,name from shipments where load_id=any($1) order by id
            """, owners, row => new Shipment(row.GetString(0), row.GetString(1), row.GetString(2)));
        var shipments = shipmentRows.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name), StringComparer.Ordinal);
        var events = (await Read("""
            select id,load_id,name from tracking_events where load_id=any($1) order by id
            """, owners, row => (Owner: row.GetString(1), Item: new Item(row.GetString(0), row.GetString(2)))))
            .ToLookup(e => e.Owner, e => e.Item, StringComparer.Ordinal);
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Id, s => s.LoadId, StringComparer.Ordinal);
        var notes = (await Read("""
            select id,shipment_id,name from dispatch_notes where shipment_id=any($1) order by id
            """, shipmentOwners.Keys.ToArray(),
            row => (Shipment: row.GetString(1), Item: new Item(row.GetString(0), row.GetString(2)))))
            .ToLookup(n => shipmentOwners[n.Shipment], n => n.Item, StringComparer.Ordinal);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        return loads.Select(load =>
        {
            var customer = load.CustomerId == null ? null : customers.GetValueOrDefault(load.CustomerId);
            var carrier = load.CarrierId == null ? null : carriers.GetValueOrDefault(load.CarrierId);
            return new Document(load.Id, load.Reference, carrier?.Name, customer?.Name, TypeName(load.EquipmentId),
                customer == null ? null : preferences.GetValueOrDefault(customer.Id),
                carrier == null ? null : profiles.GetValueOrDefault(carrier.Id),
                visits[load.Id].ToArray(), shipments[load.Id].ToArray(), events[load.Id].ToArray(),
                notes[load.Id].ToArray(), customer?.ExternalReference,
                customer?.ManagerId is string managerId ? managers.GetValueOrDefault(managerId) : null,
                extra[load.Id].ToArray());
        }).ToArray();
    }
}

public sealed class RouteSearch : SearchStore<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override bool HandlesChange(object? change) => change is Load or Customer or Stop or Facility or FacilityAlias;

    protected override async Task RefreshChange(object? before, object? after, Func<string[], Task> refresh)
    {
        await RefreshRouteChange(before, after, refresh);
    }

    protected override async Task<RouteDocument[]> ReadDocuments(string[] ids)
    {
        var loads = await Query("""
            select id,reference,customer_id from loads where id=any($1)
            """, row => (Id: row.GetString(0), Reference: row.GetString(1), CustomerId: row[2] as string),
            (object)ids);
        if (loads.Length == 0)
            return [];

        var customers = (await Read("""
            select id,name from customers where id=any($1)
            """, DistinctKeys(loads.Select(load => load.CustomerId)), ReadItem))
            .ToDictionary(item => item.Id, item => item.Name, StringComparer.Ordinal);
        var visits = await ReadVisits(loads.Select(load => load.Id).ToArray(),
            loads.Where(load => load.CustomerId != null && customers.ContainsKey(load.CustomerId))
                .ToDictionary(load => load.Id, load => load.CustomerId!, StringComparer.Ordinal));
        return loads.Select(load => new RouteDocument(load.Id, load.Reference,
            load.CustomerId == null ? null : customers.GetValueOrDefault(load.CustomerId),
            visits[load.Id].ToArray())).ToArray();
    }
}

public abstract class SearchStore<TResult>(NpgsqlConnection sql, IMongoDatabase db, string name, int size)
    where TResult : class
{
    public async Task InitializeAsync()
    {
        await using var transaction = await sql.BeginTransactionAsync();
        // Both outputs initialize the same storage tables.
        await Execute("select pg_advisory_xact_lock(24887, 14)");
        await Execute("""
            create table if not exists public.builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
            create unique index if not exists build_state on public.builds(name,(last_root is null));
            create table if not exists public.documents(
                scope uuid references public.builds on delete cascade, root text collate "C", body jsonb not null,
                primary key(scope,root));
            """);
        await transaction.CommitAsync();
    }

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var rows = await command.ExecuteReaderAsync();
        if (!await rows.ReadAsync())
            throw NoPublication();
        return rows.IsDBNull(0) ? null : JsonSerializer.Deserialize<TResult>(rows.GetString(0));
    }

    public async Task BackfillAsync()
    {
        // The empty cursor precedes all legal IDs. A null cursor marks publication.
        var state = await Query("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, row => (Scope: row.GetGuid(0), Cursor: row.GetString(1)), name);
        var (scope, cursor) = state.Single();
        while (true)
        {
            var ids = await Query("select id from loads where id>$1 order by id limit $2",
                row => row.GetString(0), cursor, size);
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
        if (!HandlesChange(after ?? before))
            return;

        await using var change = await sql.BeginTransactionAsync();
        await using var published = Command("select id from builds where name=$1 and last_root is null", name);
        if (await published.ExecuteScalarAsync() is not Guid scope)
            throw NoPublication();

        await RefreshChange(before, after, ids => Replace(scope, ids));
        await change.CommitAsync();
    }

    protected virtual bool HandlesChange(object? change) => true;

    protected abstract Task RefreshChange(object? before, object? after, Func<string[], Task> refresh);

    protected abstract Task<TResult[]> ReadDocuments(string[] ids);

    async Task Replace(Guid scope, string[] ids)
    {
        var documents = await ReadDocuments(ids);
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (documents.Length != 0)
        {
            await Execute("""
                INSERT INTO documents (scope,root,body)
                select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents));
        }
    }

    static InvalidOperationException NoPublication() => new("No published view.");

    protected async Task<bool> RefreshRouteChange(object? before, object? after, Func<string[], Task> refresh)
    {
        switch (after ?? before)
        {
            case Load load:
                await refresh([load.Id]);
                return true;
            case Customer customer:
                await RefreshOwners(customer.Id, """
                    select id from loads where customer_id=$1 and id>$2 order by id limit $3
                    """, refresh);
                return true;
            case Stop:
                await RefreshBatches(new[] { before, after }.OfType<Stop>()
                    .Where(stop => !stop.Cancelled).Select(stop => stop.LoadId), refresh);
                return true;
            case Facility facility:
                await RefreshOwners(facility.Id, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 and not s.cancelled
                    order by l.id limit $3
                    """, refresh);
                return true;
            case FacilityAlias:
                var aliases = new[] { before, after }.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var facilities = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => facilities.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length != 0)
                {
                    await RefreshOwners(pairs.Select(a => a.CustomerId).ToArray(), """
                        select distinct l.id
                        from unnest($1::text[], $4::text[]) p(customer_id,facility_id)
                        join customers c on c.id=p.customer_id
                        join loads l on l.customer_id=c.id
                        join stops s on s.load_id=l.id and s.facility_id=p.facility_id
                        where l.id>$2 and not s.cancelled order by l.id limit $3
                        """, refresh, (object)pairs.Select(a => a.FacilityId).ToArray());
                }
                return true;
            default:
                return false;
        }
    }

    protected async Task RefreshBatches(IEnumerable<string> ids, Func<string[], Task> refresh)
    {
        foreach (var batch in ids.Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).Chunk(size))
            await refresh(batch);
    }

    protected async Task RefreshOwners(object key, string query, Func<string[], Task> refresh, params object[] extra)
    {
        var cursor = "";
        while (true)
        {
            var ids = await Query(query, row => row.GetString(0), [key, cursor, size, .. extra]);
            if (ids.Length == 0)
                return;
            await refresh(ids);
            cursor = ids[^1];
        }
    }

    protected async Task<ILookup<string, Visit>> ReadVisits(string[] owners,
        IReadOnlyDictionary<string, string> matchedCustomers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled order by sequence,id
            """, owners, row => new Stop(row.GetString(0), row.GetString(1), row.GetInt32(2), row.GetString(3)));
        var facilities = await Names("facilities", stops.Select(stop => stop.FacilityId));
        var pairs = stops.Where(stop => matchedCustomers.ContainsKey(stop.LoadId) &&
                facilities.ContainsKey(stop.FacilityId))
            .Select(stop => (Customer: matchedCustomers[stop.LoadId], Facility: stop.FacilityId))
            .Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(),
            row => (Key: (row.GetString(0), row.GetString(1)), Name: row.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);

        return stops.ToLookup(stop => stop.LoadId, stop => new Visit(stop.Id, stop.Sequence,
            matchedCustomers.TryGetValue(stop.LoadId, out var customer) &&
            aliases.TryGetValue((customer, stop.FacilityId), out var alias)
                ? alias : facilities.GetValueOrDefault(stop.FacilityId)), StringComparer.Ordinal);
    }

    protected static Item ReadItem(NpgsqlDataReader row) => new(row.GetString(0), row.GetString(1));

    protected static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return new Dictionary<string, string>(StringComparer.Ordinal);

        var filter = Builders<Item>.Filter.In(item => item.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw SourceLimit();
        return rows.ToDictionary(item => item.Id, item => item.Name, StringComparer.Ordinal);
    }

    protected Task<T[]> Read<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map,
        params object[] extra) => keys.Length == 0
        ? Task.FromResult(Array.Empty<T>())
        : QueryRows(query + " limit 101", map, 100, [keys, .. extra]);

    protected Task<T[]> Query<T>(string query, Func<NpgsqlDataReader, T> map, params object[] args) =>
        QueryRows(query, map, null, args);

    async Task<T[]> QueryRows<T>(string query, Func<NpgsqlDataReader, T> map, int? maximum, object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (result.Count == maximum)
                throw SourceLimit();
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    static InvalidOperationException SourceLimit() => new("Exceeded source row limit.");

    async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
    }

    NpgsqlCommand Command(string query, params object[] args)
    {
        var command = new NpgsqlCommand(query, sql);
        foreach (var arg in args)
            command.Parameters.AddWithValue(arg);
        return command;
    }
}
