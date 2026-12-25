using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size) { }

    protected override async Task Refresh<T>(T? before, T? after, Func<string[], Task> replace)
        where T : class
    {
        if (await RefreshRoute(before, after, replace))
            return;

        object?[] images = [before, after];
        switch (after ?? before)
        {
            case Carrier carrier:
                await RefreshOwners(CarrierOwners, carrier.Id, replace);
                break;
            case Profile profile:
                await RefreshOwners("""
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, profile.Id, replace);
                break;
            case Preferences preferences:
                await RefreshOwners("""
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, preferences.Id, replace);
                break;
            case AccountManager manager:
                await RefreshOwners("""
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """, manager.Id, replace);
                break;
            case Shipment:
                await RefreshPages(images.OfType<Shipment>().Select(s => s.LoadId), replace);
                break;
            case TrackingEvent:
                await RefreshPages(images.OfType<TrackingEvent>().Select(e => e.LoadId), replace);
                break;
            case EquipmentAssignment:
                await RefreshPages(images.OfType<EquipmentAssignment>().Select(a => a.LoadId), replace);
                break;
            case Equipment unit:
                await RefreshEquipmentOwners("select $1::text", unit.Id, replace);
                break;
            case EquipmentType type:
                await RefreshEquipmentOwners("select id from equipment where type_id=$1", type.Id, replace);
                break;
            case DispatchNote:
                await RefreshOwners("""
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """, images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray(), replace);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
    }

    const string CarrierOwners = "select id from loads where carrier_id=$1 and id>$2 order by id limit $3";

    Task RefreshEquipmentOwners(string units, string key, Func<string[], Task> replace) =>
        RefreshOwners($"""
            with units(id) as ({units})
            select id as root from loads where equipment_id in (select id from units) and id>$2
            union
            select l.id from equipment_assignments a join loads l on l.id=a.load_id
            where a.equipment_id in (select id from units) and l.id>$2
            order by root limit $3
            """, key, replace);

    protected override async Task<Document[]> ReadPage(string[] ids)
    {
        var loads = await Read("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, ids, r => new Load(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string, r[4] as string),
            limitSource: false);
        var owners = loads.Select(l => l.Id).ToArray();
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            DistinctKeys(loads.Select(l => l.CarrierId)), r => new Carrier(r.GetString(0), r.GetString(1))))
            .ToDictionary(c => c.Id);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var managers = (await Read("select id,name from account_managers where id=any($1)",
            DistinctKeys(customers.Values.Select(c => c.ManagerId)),
            r => new AccountManager(r.GetString(0), r.GetString(1)))).ToDictionary(m => m.Id);
        var visits = await ReadVisits(loads.ToDictionary(l => l.Id,
            l => Lookup(customers, l.CustomerId)?.Id));

        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) order by id
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var unitKeys = DistinctKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId)));
        var units = (await Read("select id,type_id from equipment where id=any($1)", unitKeys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            DistinctKeys(units.Values.Select(e => e.TypeId)),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id);
        string? TypeName(string? id) => Lookup(types, Lookup(units, id)?.TypeId)?.Name;
        var additional = assignments.ToLookup(a => a.LoadId,
            a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)));

        var shipmentRows = await Read("select id,load_id,name from shipments where load_id=any($1) order by id",
            owners, r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Id, s => s.LoadId);
        var shipments = shipmentRows.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var notes = (await Read("select id,shipment_id,name from dispatch_notes where shipment_id=any($1) order by id",
            shipmentOwners.Keys.ToArray(),
            r => (Owner: shipmentOwners[r.GetString(1)], Value: new Item(r.GetString(0), r.GetString(2)))))
            .ToLookup(n => n.Owner, n => n.Value);
        var events = (await Read("select id,load_id,name from tracking_events where load_id=any($1) order by id",
            owners, r => (Owner: r.GetString(1), Value: new Item(r.GetString(0), r.GetString(2)))))
            .ToLookup(e => e.Owner, e => e.Value);
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        return loads.Select(load =>
        {
            var customer = Lookup(customers, load.CustomerId);
            var carrier = Lookup(carriers, load.CarrierId);
            return new Document(load.Id, load.Reference, carrier?.Name, customer?.Name, TypeName(load.EquipmentId),
                Lookup(preferences, customer?.Id), Lookup(profiles, carrier?.Id), visits[load.Id].ToArray(),
                shipments[load.Id].ToArray(), events[load.Id].ToArray(), notes[load.Id].ToArray(),
                customer?.ExternalReference, Lookup(managers, customer?.ManagerId)?.Name, additional[load.Id].ToArray());
        }).ToArray();
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size) { }

    protected override bool Handles(object? change) => change is Load or Customer or Stop or Facility or FacilityAlias;

    protected override Task Refresh<T>(T? before, T? after, Func<string[], Task> replace)
        where T : class => RefreshRoute(before, after, replace);

    protected override async Task<RouteDocument[]> ReadPage(string[] ids)
    {
        var loads = await Read("select id,reference,customer_id from loads where id=any($1)", ids,
            r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string), limitSource: false);
        var customers = (await Read("select id,name from customers where id=any($1)",
            DistinctKeys(loads.Select(l => l.CustomerId)),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(c => c.Id, c => c.Name);
        var visits = await ReadVisits(loads.ToDictionary(l => l.Id,
            l => l.CustomerId is string key && customers.ContainsKey(key) ? key : null));
        return loads.Select(l => new RouteDocument(l.Id, l.Reference, Lookup(customers, l.CustomerId),
            visits[l.Id].ToArray())).ToArray();
    }
}

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize)
    : Inputs(connection, database, pageSize) where TResult : class
{
    public Task InitializeAsync() => Command("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
            primary key(scope,root));
        """).ExecuteNonQueryAsync();

    private async Task<Guid> Published() =>
        await Command("select id from builds where name=$1 and last_root is null", name)
            .ExecuteScalarAsync() is Guid id ? id : throw new InvalidOperationException("No published view.");

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var row = await command.ExecuteReaderAsync();
        if (!await row.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return row.IsDBNull(0) ? null : JsonSerializer.Deserialize<TResult>(row.GetString(0));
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

    protected virtual bool Handles(object? change) => true;

    protected abstract Task Refresh<T>(T? before, T? after, Func<string[], Task> replace) where T : class;
    protected abstract Task<TResult[]> ReadPage(string[] ids);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (!Handles(after ?? before))
            return;

        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        await Refresh(before, after, ids => Replace(scope, ids));
        await change.CommitAsync();
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var documents = await ReadPage(ids);
        await Save(scope, ids, documents);
    }

    async Task Save(Guid scope, string[] ids, IEnumerable<TResult> documents)
    {
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents (scope,root,body) select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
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

    protected async Task<T[]> Read<T>(string query, string[] keys,
        Func<NpgsqlDataReader, T> map, string[]? pairedKeys = null, bool limitSource = true)
    {
        if (keys.Length == 0) return [];
        if (limitSource)
            query += " limit 101";
        await using var command = Command(query, pairedKeys is null ? [keys] : [keys, pairedKeys]);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (limitSource && result.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    protected static string[] DistinctKeys(IEnumerable<string?> keys) => keys.OfType<string>().Distinct().ToArray();

    protected static T? Lookup<T>(Dictionary<string, T> rows, string? key) where T : class =>
        key is null ? null : rows.GetValueOrDefault(key);

    protected async Task<ILookup<string, Visit>> ReadVisits(Dictionary<string, string?> customersByLoad)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) and not cancelled order by sequence,id
            """, customersByLoad.Keys.ToArray(),
            r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2), Facility: r.GetString(3),
                Customer: customersByLoad[r.GetString(1)]));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer: s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.ToLookup(s => s.Owner, s => new Visit(s.Id, s.Sequence,
            s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                ? alias : names.GetValueOrDefault(s.Facility)));
    }

    protected async Task<bool> RefreshRoute<T>(T? before, T? after, Func<string[], Task> replace) where T : class
    {
        object?[] images = [before, after];
        switch (after ?? before)
        {
            case Load load:
                await replace([load.Id]);
                break;
            case Customer customer:
                await RefreshOwners("""
                    select id from loads where customer_id=$1 and id>$2 order by id limit $3
                    """, customer.Id, replace);
                break;
            case Stop:
                await RefreshPages(images.OfType<Stop>().Where(s => !s.Cancelled).Select(s => s.LoadId), replace);
                break;
            case Facility facility:
                await RefreshOwners("""
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 and not s.cancelled order by l.id limit $3
                    """, facility.Id, replace);
                break;
            case FacilityAlias:
                var pairs = images.OfType<FacilityAlias>().Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var facilities = await Names("facilities", pairs.Select(p => p.FacilityId));
                var existingPairs = pairs.Where(p => facilities.ContainsKey(p.FacilityId))
                    .Select(p => new { customer_id = p.CustomerId, facility_id = p.FacilityId }).ToArray();
                if (existingPairs.Length != 0)
                    await RefreshOwners("""
                        select distinct l.id from jsonb_to_recordset($1::jsonb) p(customer_id text, facility_id text)
                        join customers c on c.id=p.customer_id join loads l on l.customer_id=c.id
                        join stops s on s.load_id=l.id and s.facility_id=p.facility_id
                        where l.id>$2 and not s.cancelled order by l.id limit $3
                        """, JsonSerializer.Serialize(existingPairs), replace);
                break;
            default:
                return false;
        }

        return true;
    }

    protected async Task RefreshPages(IEnumerable<string> owners, Func<string[], Task> replace)
    {
        foreach (var page in owners.Distinct().Order(StringComparer.Ordinal).Chunk(size))
            await replace(page);
    }

    protected async Task RefreshOwners(string query, object key, Func<string[], Task> replace)
    {
        var cursor = "";
        while (true)
        {
            var page = await Keys(query, key, cursor, size);
            if (page.Length == 0)
                return;
            await replace(page);
            cursor = page[^1];
        }
    }
}
