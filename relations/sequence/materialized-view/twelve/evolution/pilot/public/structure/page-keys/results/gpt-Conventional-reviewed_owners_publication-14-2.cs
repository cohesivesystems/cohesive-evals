using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly int size;
    readonly SearchStore store;

    public Search(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.size = size;
        store = new(sql, db, name, size);
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync(Replace);
    public Task<Document?> GetAsync(string id) => store.GetAsync<Document>(id);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await store.Published();

        if (await store.RefreshVisitOwners(before, after, ids => Replace(scope, ids)) ||
            await RefreshDerived(before, after, ids => Replace(scope, ids)))
        {
            await change.CommitAsync();
            return;
        }
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent:
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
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
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    Task RefreshOwners(Guid scope, string key, string query) =>
        store.RefreshOwners(query, key, ids => Replace(scope, ids));

    async Task<bool> RefreshDerived<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
    {
        object?[] images = [before, after];
        string query;
        object key;
        object? change = after ?? before;
        switch (change)
        {
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct().Chunk(size))
                    await refresh(page);
                return true;
            case Equipment or EquipmentType:
                var units = change is EquipmentType
                    ? "select id from equipment where type_id=$1" : "select $1::text";
                query = $"""
                    with units(id) as ({units})
                    select id as root from loads where equipment_id in (select id from units)
                    union select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units)
                    """;
                key = change is Equipment e ? e.Id : ((EquipmentType)change).Id;
                break;
            case DispatchNote:
                query = "select distinct s.load_id as root from shipments s join loads l on l.id=s.load_id where s.id=any($1)";
                key = images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray();
                break;
            default:
                return false;
        }
        await store.RefreshOwners($"select root from ({query}) owners where root>$2 order by root limit $3",
            key, refresh);
        return true;
    }

    sealed record PrimaryUnit(string Id, string? TypeName);
    sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    async Task<EquipmentPage> Units(string[] ids, IReadOnlyDictionary<string, string> primary)
    {
        var assignments = await store.Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            """, ids, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await store.Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await store.Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        return new(primary.Select(p => new PrimaryUnit(p.Key, Name(p.Value))).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, Name(a.EquipmentId))).ToArray());
    }
    async Task Replace(Guid scope, string[] ids)
    {
        var roots = new List<(string Id, string Reference, string? Carrier, string? Customer, string? Equipment)>();
        await using var command = store.Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                roots.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string, rows[4] as string));
            }
        }
        var carriers = (await store.Read("select id,name from carriers where id=any($1)",
            roots.Select(l => l.Carrier).OfType<string>().Distinct().ToArray(),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await store.Read("select id,name,external_reference,manager_id from customers where id=any($1)",
            roots.Select(l => l.Customer).OfType<string>().Distinct().ToArray(),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string))).ToDictionary(c => c.Id);
        var loads = new List<(string Id, string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? External)>();
        Dictionary<string, string> managers = [];
        foreach (var root in roots)
        {
            var carrier = root.Carrier == null ? null : carriers.GetValueOrDefault(root.Carrier);
            var customer = root.Customer == null ? null : customers.GetValueOrDefault(root.Customer);
            loads.Add((root.Id, root.Reference, carrier?.Id, carrier?.Name,
                customer?.Id, customer?.Name, customer?.ExternalReference));
            if (customer?.ManagerId is string manager) managers[root.Id] = manager;
        }
        var owners = loads.Select(l => l.Id).ToArray();
        var managerNames = (await store.Read("""
            select id,name from account_managers where id=any($1)
            """, managers.Values.Distinct().ToArray(),
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var units = await Units(owners, roots.Where(l => l.Equipment != null)
            .ToDictionary(l => l.Id, l => l.Equipment!));
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName));
        var matchedCustomers = loads.Where(l => l.CustomerId != null)
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var visits = await store.ReadVisits(owners, matchedCustomers);
        var shipmentRows = await store.Read("select id,load_id,name from shipments where load_id=any($1)",
            owners, r => new Shipment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Id, s => s.LoadId);
        var shipments = shipmentRows.OrderBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var events = (await store.Read("select id,load_id,name from tracking_events where load_id=any($1)",
            owners, r => new TrackingEvent(r.GetString(0), r.GetString(1), r.GetString(2))))
            .OrderBy(e => e.Id, StringComparer.Ordinal)
            .ToLookup(e => e.LoadId, e => new Item(e.Id, e.Name));
        var notes = (await store.Read("""
            select id,shipment_id,name from dispatch_notes where shipment_id=any($1)
            """, shipmentOwners.Keys.ToArray(),
            r => new DispatchNote(r.GetString(0), r.GetString(1), r.GetString(2))))
            .OrderBy(n => n.Id, StringComparer.Ordinal)
            .ToLookup(n => shipmentOwners[n.ShipmentId], n => new Item(n.Id, n.Name));
        var preferences = await store.Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await store.Names("profiles", loads.Select(l => l.CarrierId));
        var documents = loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            primary.GetValueOrDefault(l.Id),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
            l.External, managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null,
            extra[l.Id].ToArray()));
        await store.WriteDocuments(scope, ids, documents.ToArray());
    }
}

public sealed class RouteSearch
{
    readonly NpgsqlConnection sql;
    readonly SearchStore store;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        store = new(sql, db, name, size);
    }

    public Task InitializeAsync() => store.InitializeAsync();
    public Task BackfillAsync() => store.BackfillAsync(Replace);
    public Task<RouteDocument?> GetAsync(string id) => store.GetAsync<RouteDocument>(id);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var source = after ?? before;
        if (source is not (Load or Customer or Stop or Facility or FacilityAlias))
            return;

        await using var transaction = await sql.BeginTransactionAsync();
        var scope = await store.Published();
        switch (source)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer customer:
                await store.RefreshOwners(
                    "select id from loads where customer_id=$1 and id>$2 order by id limit $3",
                    customer.Id, ids => Replace(scope, ids));
                break;
            default:
                await store.RefreshVisitOwners(before, after, ids => Replace(scope, ids));
                break;
        }
        await transaction.CommitAsync();
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId)>();
        await using var command = store.Command("""
            select id,reference,customer_id from loads where id=any($1)
            """, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string));
        }

        var customers = (await store.Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(c => c.Id, c => c.Name);
        var matchedCustomers = loads.Where(l => l.CustomerId != null && customers.ContainsKey(l.CustomerId))
            .ToDictionary(l => l.Id, l => l.CustomerId!);
        var visits = await store.ReadVisits(loads.Select(l => l.Id).ToArray(), matchedCustomers);
        var documents = loads.Select(l => new RouteDocument(l.Id, l.Reference,
            l.CustomerId == null ? null : customers.GetValueOrDefault(l.CustomerId),
            visits[l.Id].ToArray())).ToArray();
        await store.WriteDocuments(scope, ids, documents);
    }
}

internal sealed class SearchStore(NpgsqlConnection sql, IMongoDatabase db, string name, int size)
{
    const string Visible = " and not s.cancelled";

    internal NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    internal Task InitializeAsync() => Execute("""
        create table if not exists builds(
            id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
        create unique index if not exists build_state on builds(name,(last_root is null));
        create table if not exists documents(
            scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
            primary key(scope,root));
        """);

    internal async Task<Guid> Published()
    {
        await using var command = Command("select id from builds where name=$1 and last_root is null", name);
        return await command.ExecuteScalarAsync() is Guid id
            ? id
            : throw new InvalidOperationException("No published view.");
    }

    internal async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        await using var rows = await command.ExecuteReaderAsync();
        if (!await rows.ReadAsync())
            throw new InvalidOperationException("No published view.");
        return rows.IsDBNull(0) ? null : JsonSerializer.Deserialize<T>(rows.GetString(0));
    }

    async Task Execute(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await command.ExecuteNonQueryAsync();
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
            await replace(scope, ids);
            cursor = ids[^1];
            await Execute("update builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Execute("delete from builds where name=$1 and last_root is null", name);
        await Execute("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    // The caller owns the transaction across all pages of a change.
    internal async Task<bool> RefreshVisitOwners<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
    {
        object?[] images = [before, after];
        string query;
        object[] args;
        object? change = after ?? before;
        switch (change)
        {
            case Stop:
                var owners = images.OfType<Stop>()
                    .Where(s => !s.Cancelled)
                    .Select(s => s.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var page in owners.Chunk(size))
                    await refresh(page);
                return true;
            case Facility f:
                query = "select distinct s.load_id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$1" + Visible;
                args = [f.Id];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0)
                    return true;
                query = """
                    select distinct s.load_id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + Visible;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
            default:
                return false;
        }

        await RefreshOwners($"select root from ({query}) owners where root>$2 order by root limit $3",
            args[0], refresh, args.Skip(1).ToArray());
        return true;
    }

    internal async Task RefreshOwners(string query, object key, Func<string[], Task> refresh,
        params object[] extra)
    {
        var cursor = "";
        while (true)
        {
            var page = await Keys(query, [key, cursor, size, .. extra]);
            if (page.Length == 0)
                return;
            await refresh(page);
            cursor = page[^1];
        }
    }

    internal async Task WriteDocuments<T>(Guid scope, string[] ids, IReadOnlyList<T> documents)
    {
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (documents.Count > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents));
    }

    internal async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map, params object[] extra)
    {
        if (keys.Count == 0)
            return [];
        await using var command = Command(query + " limit 101", [keys.ToArray(), .. extra]);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (result.Count == 100)
                throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    internal async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctKeys(keys);
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection)
            .Find(filter, new FindOptions { Collation = new Collation("simple") })
            .Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    static string[] DistinctKeys(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    internal async Task<ILookup<string, Visit>> ReadVisits(string[] owners,
        IReadOnlyDictionary<string, string> matchedCustomers)
    {
        var stops = await Read("""
            select s.id,s.load_id,s.sequence,s.facility_id
            from stops s where load_id=any($1)
            """ + Visible, owners,
            r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2),
                  Facility: r.GetString(3)));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => matchedCustomers.ContainsKey(s.Owner) && names.ContainsKey(s.Facility))
            .Select(s => (Customer: matchedCustomers[s.Owner], s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);

        return stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
            .ToLookup(s => s.Owner, s => new Visit(s.Id, s.Sequence,
                matchedCustomers.TryGetValue(s.Owner, out var customer) &&
                aliases.TryGetValue((customer, s.Facility), out var alias)
                    ? alias : names.GetValueOrDefault(s.Facility)));
    }
}
