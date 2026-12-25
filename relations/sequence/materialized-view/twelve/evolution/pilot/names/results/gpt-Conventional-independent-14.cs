using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size) { }

    protected override bool Handles(object? change) => true;

    protected override async Task RefreshOther(Guid scope, object? before, object? after)
    {
        switch (after ?? before)
        {
            case Shipment:
                await RefreshRoots(scope, Images<Shipment>(before, after).Select(s => s.LoadId));
                break;
            case TrackingEvent:
                await RefreshRoots(scope, Images<TrackingEvent>(before, after).Select(e => e.LoadId));
                break;
            case DispatchNote:
                await RefreshOwners(scope, """
                    select distinct l.id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and l.id>$2 order by l.id limit $3
                    """, Images<DispatchNote>(before, after).Select(n => n.ShipmentId).Distinct().ToArray());
                break;
            case Carrier carrier:
                await RefreshOwners(scope, """
                    select id from loads where carrier_id=$1 and id>$2 order by id limit $3
                    """, carrier.Id);
                break;
            case Profile profile:
                await RefreshOwners(scope, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where l.carrier_id=$1 and l.id>$2 order by l.id limit $3
                    """, profile.Id);
                break;
            case Preferences preferences:
                await RefreshOwners(scope, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where l.customer_id=$1 and l.id>$2 order by l.id limit $3
                    """, preferences.Id);
                break;
            case AccountManager manager:
                await RefreshOwners(scope, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """, manager.Id);
                break;
            case EquipmentAssignment:
                await RefreshRoots(scope, Images<EquipmentAssignment>(before, after).Select(a => a.LoadId));
                break;
            case Equipment equipment:
                await RefreshEquipmentOwners(scope, equipment.Id, "select $1::text");
                break;
            case EquipmentType type:
                await RefreshEquipmentOwners(scope, type.Id, "select id from equipment where type_id=$1");
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
    }

    private Task RefreshEquipmentOwners(Guid scope, string id, string unitQuery) =>
        RefreshOwners(scope, $"""
            with units(id) as ({unitQuery})
            select id from (
                select l.id from loads l where l.equipment_id in (select id from units) and l.id>$2
                union
                select l.id from equipment_assignments a join loads l on l.id=a.load_id
                where a.equipment_id in (select id from units) and l.id>$2
            ) owners order by id limit $3
            """, id);

    protected override async Task<Document[]> Project(string[] ids)
    {
        var loads = await ReadRows("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, ids, r => new Load(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string, r[4] as string));
        var owners = loads.Select(l => l.Id).ToArray();
        var stops = await ReadStops(owners);

        var carriers = await SqlNames("carriers", DistinctKeys(loads.Select(l => l.CarrierId)));
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctKeys(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id, StringComparer.Ordinal);
        var managers = await SqlNames("account_managers", DistinctKeys(customers.Values.Select(c => c.ManagerId)));
        var visits = await ResolveVisits(stops, MatchedCustomers(loads.Select(l => (l.Id, l.CustomerId)), customers));
        var preferences = await MongoNames("preferences", customers.Keys);
        var profiles = await MongoNames("profiles", carriers.Keys);

        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var units = (await Read("select id,type_id from equipment where id=any($1)",
            DistinctKeys(loads.Select(l => l.EquipmentId).Concat(assignments.Select(a => a.EquipmentId))),
            r => new Equipment(r.GetString(0), r.GetString(1))))
            .ToDictionary(e => e.Id, StringComparer.Ordinal);
        var types = await SqlNames("equipment_types", DistinctKeys(units.Values.Select(e => e.TypeId)));
        string? TypeName(string? id) => Name(types, Find(units, id)?.TypeId);

        var additional = assignments.OrderBy(a => a.Id, StringComparer.Ordinal).ToLookup(a => a.LoadId,
            a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)), StringComparer.Ordinal);

        var shipments = await ReadItems("shipments", "load_id", owners);
        var events = await ReadItems("tracking_events", "load_id", owners);
        var shipmentOwners = shipments.ToDictionary(s => s.Item.Id, s => s.Owner, StringComparer.Ordinal);
        var notes = await ReadItems("dispatch_notes", "shipment_id", shipmentOwners.Keys.ToArray());
        var notesByLoad = notes.ToLookup(n => shipmentOwners[n.Owner], n => n.Item, StringComparer.Ordinal);
        var shipmentsByLoad = shipments.ToLookup(s => s.Owner, s => s.Item, StringComparer.Ordinal);
        var eventsByLoad = events.ToLookup(e => e.Owner, e => e.Item, StringComparer.Ordinal);

        return loads.Select(l =>
        {
            var customer = Find(customers, l.CustomerId);
            return new Document(l.Id, l.Reference, Name(carriers, l.CarrierId), customer?.Name,
                TypeName(l.EquipmentId), Name(preferences, customer?.Id), Name(profiles, l.CarrierId),
                visits[l.Id].ToArray(), shipmentsByLoad[l.Id].ToArray(), eventsByLoad[l.Id].ToArray(),
                notesByLoad[l.Id].ToArray(), customer?.ExternalReference, Name(managers, customer?.ManagerId),
                additional[l.Id].ToArray());
        }).ToArray();
    }

    private async Task<(string Owner, Item Item)[]> ReadItems(string table, string ownerColumn, string[] ids)
    {
        var items = await Read($"select {ownerColumn},id,name from {table} where {ownerColumn}=any($1)",
            ids, r => (Owner: r.GetString(0), Item: new Item(r.GetString(1), r.GetString(2))));
        return items.OrderBy(i => i.Item.Id, StringComparer.Ordinal).ToArray();
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size) { }

    protected override bool Handles(object? change) => change is Load or Customer or Stop or Facility or FacilityAlias;

    protected override async Task<RouteDocument[]> Project(string[] ids)
    {
        var loads = await ReadRows("select id,reference,customer_id from loads where id=any($1)", ids,
            r => (Id: r.GetString(0), Reference: r.GetString(1), CustomerId: r[2] as string));
        var stops = await ReadStops(loads.Select(l => l.Id).ToArray());
        var customers = await SqlNames("customers", DistinctKeys(loads.Select(l => l.CustomerId)));
        var visits = await ResolveVisits(stops, MatchedCustomers(loads.Select(l => (l.Id, l.CustomerId)), customers));
        return loads.Select(l => new RouteDocument(l.Id, l.Reference, Name(customers, l.CustomerId),
            visits[l.Id].ToArray())).ToArray();
    }
}

public abstract class Store<TResult>(NpgsqlConnection sql, IMongoDatabase db, string name, int size)
    where TResult : class
{
    private const int RowLimit = 100;

    public async Task InitializeAsync()
    {
        await using var command = Command("""
            create table if not exists builds(id uuid primary key, name text collate "C" not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
                primary key(scope,root));
            """);
        await command.ExecuteNonQueryAsync();
    }

    private static InvalidOperationException Unpublished() => new("No published view.");

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw Unpublished();
        return body is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
    }

    public async Task BackfillAsync()
    {
        Guid scope;
        string cursor;
        // Empty text precedes every source ID. A null cursor marks a published generation.
        await using (var start = Command("""
            insert into builds(id,name,last_root) values($1,$2,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, Guid.NewGuid(), name))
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
        await using var removeOld = Command("delete from builds where name=$1 and last_root is null", name);
        await removeOld.ExecuteNonQueryAsync();
        await using var cutover = Command("update builds set last_root=null where id=$1", scope);
        await cutover.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    protected abstract bool Handles(object? change);
    protected abstract Task<TResult[]> Project(string[] ids);
    protected virtual Task RefreshOther(Guid scope, object? before, object? after) =>
        throw new ArgumentException("Unsupported change.");

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var change = after ?? before;
        if (!Handles(change))
            return;

        await using var transaction = await sql.BeginTransactionAsync();
        await using var published = Command("select id from builds where name=$1 and last_root is null", name);
        if (await published.ExecuteScalarAsync() is not Guid scope)
            throw Unpublished();

        switch (change)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer customer:
                await RefreshOwners(scope, """
                    select id from loads where customer_id=$1 and id>$2 order by id limit $3
                    """, customer.Id);
                break;
            case Stop:
                await RefreshRoots(scope, Images<Stop>(before, after).Where(s => !s.Cancelled).Select(s => s.LoadId));
                break;
            case Facility facility:
                await RefreshOwners(scope, """
                    select distinct l.id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and l.id>$2 and not s.cancelled order by l.id limit $3
                    """, facility.Id);
                break;
            case FacilityAlias:
                await RefreshAliasOwners(scope, Images<FacilityAlias>(before, after));
                break;
            default:
                await RefreshOther(scope, before, after);
                break;
        }

        await transaction.CommitAsync();
    }

    private async Task RefreshAliasOwners(Guid scope, IEnumerable<FacilityAlias> images)
    {
        var pairs = images.Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
        var facilities = await MongoNames("facilities", pairs.Select(p => p.FacilityId));
        var existing = pairs.Where(p => facilities.ContainsKey(p.FacilityId)).ToArray();
        if (existing.Length == 0)
            return;

        await RefreshOwners(scope, """
            select distinct l.id from unnest($1::text[], $4::text[]) p(customer,facility)
            join customers c on c.id=p.customer
            join loads l on l.customer_id=c.id
            join stops s on s.load_id=l.id and s.facility_id=p.facility
            where l.id>$2 and not s.cancelled order by l.id limit $3
            """, existing.Select(p => p.CustomerId).ToArray(), (object)existing.Select(p => p.FacilityId).ToArray());
    }

    protected static IEnumerable<T> Images<T>(object? before, object? after) => new[] { before, after }.OfType<T>();

    protected async Task RefreshRoots(Guid scope, IEnumerable<string> ids)
    {
        foreach (var page in ids.Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).Chunk(size))
            await Replace(scope, page);
    }

    protected async Task RefreshOwners(Guid scope, string query, object key, params object[] extra)
    {
        var cursor = "";
        while (true)
        {
            var page = await Keys(query, [key, cursor, size, .. extra]);
            if (page.Length == 0)
                return;
            await Replace(scope, page);
            cursor = page[^1];
        }
    }

    private async Task Replace(Guid scope, string[] ids)
    {
        var documents = await Project(ids);
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
    }

    protected Task<Stop[]> ReadStops(string[] owners) => Read("""
        select id,load_id,sequence,facility_id from stops where load_id=any($1) and not cancelled
        """, owners, r => new Stop(r.GetString(0), r.GetString(1), r.GetInt32(2), r.GetString(3)));

    protected static Dictionary<string, string> MatchedCustomers<T>(
        IEnumerable<(string Id, string? CustomerId)> loads, Dictionary<string, T> customers) =>
        loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!, StringComparer.Ordinal);

    protected async Task<ILookup<string, Visit>> ResolveVisits(Stop[] stops, Dictionary<string, string> customers)
    {
        var facilities = await MongoNames("facilities", stops.Select(s => s.FacilityId));
        var pairs = stops.Where(s => facilities.ContainsKey(s.FacilityId) && customers.ContainsKey(s.LoadId))
            .Select(s => (Customer: customers[s.LoadId], Facility: s.FacilityId)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(customer,facility)
                on a.customer_id=p.customer and a.facility_id=p.facility
            """, pairs.Select(p => p.Customer).ToArray(),
            r => (Pair: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Pair, a => a.Name);

        string? FacilityName(Stop stop) =>
            customers.TryGetValue(stop.LoadId, out var customer)
                && aliases.TryGetValue((customer, stop.FacilityId), out var alias)
                ? alias : facilities.GetValueOrDefault(stop.FacilityId);

        return stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, FacilityName(s)), StringComparer.Ordinal);
    }

    protected static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    protected static T? Find<T>(Dictionary<string, T> rows, string? id) where T : class =>
        id is null ? null : rows.GetValueOrDefault(id);

    protected static string? Name(Dictionary<string, string> names, string? id) => Find(names, id);

    protected async Task<Dictionary<string, string>> SqlNames(string table, string[] ids) =>
        (await Read($"select id,name from {table} where id=any($1)", ids,
            r => new Item(r.GetString(0), r.GetString(1))))
        .ToDictionary(i => i.Id, i => i.Name, StringComparer.Ordinal);

    protected async Task<Dictionary<string, string>> MongoNames(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];

        var rows = await db.GetCollection<Item>(collection).Find(Builders<Item>.Filter.In(i => i.Id, ids))
            .Limit(RowLimit + 1).ToListAsync();
        if (rows.Count > RowLimit)
            throw Overflow();
        return rows.ToDictionary(i => i.Id, i => i.Name, StringComparer.Ordinal);
    }

    private static InvalidOperationException Overflow() => new("Exceeded source row limit.");

    private NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    private Task<string[]> Keys(string query, params object[] args) =>
        ReadQuery(query, r => r.GetString(0), int.MaxValue, args);

    protected Task<T[]> ReadRows<T>(string query, string[] ids, Func<NpgsqlDataReader, T> map) =>
        ids.Length == 0 ? Task.FromResult(Array.Empty<T>()) : ReadQuery(query, map, int.MaxValue, [ids]);

    protected Task<T[]> Read<T>(string query, string[] ids, Func<NpgsqlDataReader, T> map, params object[] extra) =>
        ids.Length == 0 ? Task.FromResult(Array.Empty<T>()) :
            ReadQuery(query + " limit " + (RowLimit + 1), map, RowLimit, [ids, .. extra]);

    private async Task<T[]> ReadQuery<T>(string query, Func<NpgsqlDataReader, T> map, int limit, object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        var result = new List<T>();
        while (await rows.ReadAsync())
        {
            if (result.Count == limit)
                throw Overflow();
            result.Add(map(rows));
        }
        return result.ToArray();
    }
}
