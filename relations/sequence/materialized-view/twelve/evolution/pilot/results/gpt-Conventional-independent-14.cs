using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size, isRoute: false)
    {
    }

    protected override async Task ApplyChange<T>(Guid scope, T? before, T? after) where T : class
    {
        if (await ApplyRouteChange(scope, before, after))
            return;

        switch (after ?? before)
        {
            case Shipment or TrackingEvent or EquipmentAssignment:
                await RefreshBatches(scope, new object?[] { before, after }.OfType<object>().Select(row => row switch
                {
                    Shipment shipment => shipment.LoadId,
                    TrackingEvent tracking => tracking.LoadId,
                    EquipmentAssignment assignment => assignment.LoadId,
                    _ => throw new ArgumentException("Expected a child record.")
                }));
                break;
            case AccountManager manager:
                await RefreshOwners(scope, """
                    select distinct l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """, manager.Id);
                break;
            case Carrier carrier:
                await RefreshOwners(scope, """
                    select id from loads where carrier_id=$1 and id>$2 order by id limit $3
                    """, carrier.Id);
                break;
            case Profile profile:
                await RefreshOwners(scope, """
                    select l.id from carriers c join loads l on l.carrier_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, profile.Id);
                break;
            case Preferences preferences:
                await RefreshOwners(scope, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, preferences.Id);
                break;
            case Equipment equipment:
                await RefreshEquipmentOwners(scope, equipment.Id, "select $1::text");
                break;
            case EquipmentType type:
                await RefreshEquipmentOwners(scope, type.Id, "select id from equipment where type_id=$1");
                break;
            case DispatchNote:
                var shipmentIds = new object?[] { before, after }.OfType<DispatchNote>()
                    .Select(note => note.ShipmentId).Distinct().ToArray();
                await RefreshOwners(scope, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """, shipmentIds);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
    }

    Task RefreshEquipmentOwners(Guid scope, string id, string units) => RefreshOwners(scope, $"""
        with units(id) as ({units})
        select l.id from loads l where l.equipment_id in (select id from units) and l.id>$2
        union
        select l.id from equipment_assignments a join loads l on l.id=a.load_id
        where a.equipment_id in (select id from units) and l.id>$2
        order by id limit $3
        """, id);

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadLoads("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, ids, r => new Load(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string, r[4] as string));
        var owners = loads.Select(load => load.Id).ToArray();
        var carriers = await ReadNames("carriers", loads.Select(load => load.CarrierId));
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctKeys(loads.Select(load => load.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(customer => customer.Id);
        var managers = await ReadNames("account_managers", customers.Values.Select(customer => customer.ManagerId));
        var visits = await ReadVisits(loads.Select(load => (load.Id,
            load.CustomerId is string id && customers.ContainsKey(id) ? id : null)).ToDictionary());
        var units = await ReadUnits(loads, owners);
        var shipments = await ReadChildren("shipments", owners);
        var events = await ReadChildren("tracking_events", owners);
        var shipmentOwners = shipments.ToDictionary(shipment => shipment.Item.Id, shipment => shipment.Owner);
        var notes = (await Read("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1) order by id collate "C"
            """, shipmentOwners.Keys.ToArray(),
            r => (Owner: shipmentOwners[r.GetString(0)], Item: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(note => note.Owner, note => note.Item);
        var preferences = await MongoNames("preferences", customers.Keys);
        var profiles = await MongoNames("profiles", carriers.Keys);
        var shipmentsByOwner = shipments.ToLookup(shipment => shipment.Owner, shipment => shipment.Item);
        var eventsByOwner = events.ToLookup(tracking => tracking.Owner, tracking => tracking.Item);

        await Save(scope, ids, loads.Select(load =>
        {
            var customer = Lookup(customers, load.CustomerId);
            return new Document(load.Id, load.Reference, Lookup(carriers, load.CarrierId), customer?.Name,
                units.TypeName(load.EquipmentId), Lookup(preferences, customer?.Id),
                Lookup(profiles, load.CarrierId), visits[load.Id].ToArray(),
                shipmentsByOwner[load.Id].ToArray(), eventsByOwner[load.Id].ToArray(), notes[load.Id].ToArray(),
                customer?.ExternalReference, Lookup(managers, customer?.ManagerId), units.Additional[load.Id].ToArray());
        }));
    }

    Task<(string Owner, Item Item)[]> ReadChildren(string table, string[] owners) =>
        Read($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\"", owners,
            r => (r.GetString(0), new Item(r.GetString(1), r.GetString(2))));

    async Task<(Func<string?, string?> TypeName, ILookup<string, AssignedUnit> Additional)> ReadUnits(
        Load[] loads, string[] owners)
    {
        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) order by id collate "C"
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var keys = DistinctKeys(loads.Select(load => load.EquipmentId)
            .Concat(assignments.Select(assignment => assignment.EquipmentId)));
        var equipment = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(unit => unit.Id);
        var types = await ReadNames("equipment_types", equipment.Values.Select(unit => unit.TypeId));

        string? TypeName(string? id) => Lookup(types, Lookup(equipment, id)?.TypeId);

        return (TypeName, assignments.ToLookup(assignment => assignment.LoadId, assignment =>
            new AssignedUnit(assignment.Id, assignment.EquipmentId, TypeName(assignment.EquipmentId))));
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size, isRoute: true)
    {
    }

    protected override bool Handles(object? change) => change is Load or Customer or Stop or Facility or FacilityAlias;

    protected override async Task ApplyChange<T>(Guid scope, T? before, T? after) where T : class =>
        await ApplyRouteChange(scope, before, after);

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = await ReadLoads("select id,reference,customer_id from loads where id=any($1)", ids,
            r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string));
        var customers = await ReadNames("customers", loads.Select(load => load.CustomerId));
        var visits = await ReadVisits(loads.Select(load => (load.Id,
            load.CustomerId is string id && customers.ContainsKey(id) ? id : null)).ToDictionary());
        await Save(scope, ids, loads.Select(load => new RouteDocument(load.Id, load.Reference,
            Lookup(customers, load.CustomerId), visits[load.Id].ToArray())));
    }
}

public abstract class Store<TResult>(NpgsqlConnection sql, IMongoDatabase db, string name, int size, bool isRoute)
    where TResult : class
{
    public Task InitializeAsync() => Execute("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text not null, last_root text,
            is_route boolean not null default false);
        create unique index if not exists build_state on builds(name,is_route,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);

    async Task<Guid> Published() =>
        await Scalar("select id from builds where name=$1 and last_root is null and is_route=$2", name, isRoute)
            is Guid id ? id : throw new InvalidOperationException("No published view.");

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null and b.is_route=$3
            """, name, id, isRoute);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return row[0] is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
    }

    public async Task BackfillAsync()
    {
        Guid scope;
        string cursor;
        // A null cursor denotes the published generation. Empty text precedes every legal ID.
        await using (var start = Command("""
            insert into builds(name,last_root,is_route) values($1,'',$2)
            on conflict(name,is_route,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name, isRoute))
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
            await Execute("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from builds where name=$1 and last_root is null and is_route=$2", name, isRoute);
        await Execute("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (!Handles(after ?? before))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        await ApplyChange(scope, before, after);
        await change.CommitAsync();
    }

    protected virtual bool Handles(object? change) => true;
    protected abstract Task ApplyChange<T>(Guid scope, T? before, T? after) where T : class;
    protected abstract Task Replace(Guid scope, string[] ids);

    protected async Task<bool> ApplyRouteChange<T>(Guid scope, T? before, T? after) where T : class
    {
        object?[] images = [before, after];
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                return true;
            case Customer customer:
                await RefreshOwners(scope, """
                    select id from loads where customer_id=$1 and id>$2 order by id limit $3
                    """, customer.Id);
                return true;
            case Stop:
                await RefreshBatches(scope, images.OfType<Stop>().Where(stop => !stop.Cancelled)
                    .Select(stop => stop.LoadId));
                return true;
            case Facility facility:
                await RefreshOwners(scope, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 and not s.cancelled order by l.id limit $3
                    """, facility.Id);
                return true;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().ToArray();
                var facilities = await MongoNames("facilities", aliases.Select(alias => alias.FacilityId));
                var pairs = aliases.Where(alias => facilities.ContainsKey(alias.FacilityId))
                    .Select(alias => (alias.CustomerId, alias.FacilityId)).Distinct().ToArray();
                if (pairs.Length != 0)
                {
                    await RefreshOwners(scope, """
                        select distinct l.id from unnest($1::text[], $4::text[]) p(customer_id,facility_id)
                        join customers c on c.id=p.customer_id
                        join loads l on l.customer_id=c.id
                        join stops s on s.load_id=l.id and s.facility_id=p.facility_id
                        where l.id>$2 and not s.cancelled order by l.id limit $3
                        """, pairs.Select(pair => pair.CustomerId).ToArray(),
                        (object)pairs.Select(pair => pair.FacilityId).ToArray());
                }
                return true;
            default:
                return false;
        }
    }

    protected async Task RefreshBatches(Guid scope, IEnumerable<string> roots)
    {
        foreach (var batch in roots.Distinct().Order(StringComparer.Ordinal).Chunk(size))
            await Replace(scope, batch);
    }

    protected async Task RefreshOwners(Guid scope, string query, object key, params object[] extra)
    {
        string cursor = "";
        while (true)
        {
            var ids = await Keys(query, [key, cursor, size, .. extra]);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    protected async Task<ILookup<string, Visit>> ReadVisits(IReadOnlyDictionary<string, string?> customers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled order by sequence,id collate "C"
            """, customers.Keys.ToArray(),
            r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2), Facility: r.GetString(3)));
        var facilities = await MongoNames("facilities", stops.Select(stop => stop.Facility));
        var pairs = stops.Select(stop => (Customer: customers[stop.Owner], stop.Facility))
            .Where(pair => pair.Customer != null && facilities.ContainsKey(pair.Facility))
            .Select(pair => (Customer: pair.Customer!, pair.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(pair => pair.Customer).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(pair => pair.Facility).ToArray())).ToDictionary(alias => alias.Key, alias => alias.Name);
        return stops.ToLookup(stop => stop.Owner, stop =>
        {
            var customer = customers[stop.Owner];
            return new Visit(stop.Id, stop.Sequence,
                customer != null && aliases.TryGetValue((customer, stop.Facility), out var alias)
                    ? alias : Lookup(facilities, stop.Facility));
        });
    }

    protected async Task Save(Guid scope, string[] ids, IEnumerable<TResult> documents)
    {
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await Execute("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
    }

    protected static string[] DistinctKeys(IEnumerable<string?> keys) => keys.OfType<string>().Distinct().ToArray();

    protected static T? Lookup<T>(IReadOnlyDictionary<string, T> values, string? key) where T : class =>
        key == null ? null : values.GetValueOrDefault(key);

    protected async Task<Dictionary<string, string>> ReadNames(string table, IEnumerable<string?> keys) =>
        (await Read($"select id,name from {table} where id=any($1)", DistinctKeys(keys),
            r => new Item(r.GetString(0), r.GetString(1)))).ToDictionary(item => item.Id, item => item.Name);

    protected async Task<Dictionary<string, string>> MongoNames(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var rows = await db.GetCollection<Item>(collection)
            .Find(Builders<Item>.Filter.In(item => item.Id, ids)).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(item => item.Id, item => item.Name);
    }

    protected Task<T[]> ReadLoads<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map) =>
        ReadRows(query, map, null, (object)keys);

    protected Task<T[]> Read<T>(string query, string[] keys, Func<NpgsqlDataReader, T> map, params object[] extra) =>
        keys.Length == 0 ? Task.FromResult(Array.Empty<T>()) : ReadRows(query + " limit 101", map, 100, [keys, .. extra]);

    Task<string[]> Keys(string query, params object[] args) => ReadRows(query, row => row.GetString(0), null, args);

    async Task<T[]> ReadRows<T>(string query, Func<NpgsqlDataReader, T> map, int? rowLimit, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (result.Count == rowLimit)
                throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    async Task<object?> Scalar(string query, params object[] args)
    {
        await using var command = Command(query, args);
        return await command.ExecuteScalarAsync();
    }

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
