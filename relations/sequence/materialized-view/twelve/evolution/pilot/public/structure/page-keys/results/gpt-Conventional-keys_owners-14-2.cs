using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

internal sealed class LoadView
{
    readonly NpgsqlConnection sql;
    readonly string name;
    readonly int size;
    readonly IMongoDatabase db;

    public LoadView(NpgsqlConnection sql, IMongoDatabase db, string name, int size)
    {
        this.sql = sql;
        this.name = name;
        this.size = size;
        this.db = db;
    }

    public NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    public async Task InitializeAsync()
    {
        await using var command = Command("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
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

    public async Task<T?> GetAsync<T>(string id) where T : class
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw new InvalidOperationException("No published view.");
        return body is string json ? JsonSerializer.Deserialize<T>(json) : null;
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

    public async Task BackfillAsync(Func<Guid, string[], Task> replace)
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

    public async Task ApplyAsync(Func<Guid, Task> refresh)
    {
        await using var change = await sql.BeginTransactionAsync();
        await refresh(await Published());
        await change.CommitAsync();
    }

    public static bool IsRouteChange(object? change) =>
        change is Load or Customer or Stop or Facility or FacilityAlias;

    public async Task RefreshRoots(IEnumerable<string> ids, Func<string[], Task> refresh)
    {
        foreach (var page in ids.Distinct(StringComparer.Ordinal).Chunk(size))
            await refresh(page);
    }

    public Task RefreshOwners(string key, string query, Func<string[], Task> refresh) =>
        RefreshOwners(query, [key], refresh);

    public async Task RefreshRouteChanges(object? before, object? after, Func<string[], Task> refresh)
    {
        object?[] images = [before, after];
        string query;
        object[] args;
        object? change = after ?? before;
        switch (change)
        {
            case Load load:
                await refresh([load.Id]);
                return;
            case Customer customer:
                await RefreshOwners(customer.Id, "select id from loads where customer_id=$1 and id>$2 order by id limit $3", refresh);
                return;
            case Stop:
                await RefreshRoots(images.OfType<Stop>().Where(s => !s.Cancelled)
                    .Select(s => s.LoadId).Order(StringComparer.Ordinal), refresh);
                return;
            case Facility f:
                query = """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 and not s.cancelled
                    order by s.load_id limit $3
                    """;
                args = [f.Id];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return;
                query = """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where s.load_id>$2 and not s.cancelled
                    order by s.load_id limit $3
                    """;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
            default:
                throw new ArgumentException("Unsupported route change.");
        }
        await RefreshOwners(query, args, refresh);
    }

    public async Task RefreshOwners(string query, object[] args, Func<string[], Task> refresh)
    {
        var cursor = "";
        while (true)
        {
            var page = await Keys(query,
                [args[0], cursor, size, .. args.Skip(1)]);
            if (page.Length == 0) return;
            await refresh(page);
            cursor = page[^1];
        }
    }

    public async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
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

    public async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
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

    public async Task<ILookup<string, Visit>> ReadVisits(string[] ids,
        IReadOnlyDictionary<string, string?> customers)
    {
        var stops = await Read("""
            select s.id,s.load_id,s.sequence,s.facility_id
            from stops s
            where s.load_id=any($1) and not s.cancelled
            order by s.sequence,s.id
            """, ids,
            r => (Id:r.GetString(0), Owner:r.GetString(1), Sequence:r.GetInt32(2),
                  Facility:r.GetString(3), Customer:customers[r.GetString(1)]));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.ToLookup(s => s.Owner, s => new Visit(s.Id, s.Sequence,
            s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                ? alias : names.GetValueOrDefault(s.Facility)));
    }

    public async Task Write<T>(Guid scope, string[] ids, T[] documents)
    {
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (documents.Length > 0)
            await Execute("""
                INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents));
    }
}

public sealed class RouteSearch
{
    readonly LoadView view;

    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        view = new(sql, db, name, size);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync(Replace);
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync<RouteDocument>(id);

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        LoadView.IsRouteChange(after ?? before)
            ? view.ApplyAsync(scope => view.RefreshRouteChanges(before, after, ids => Replace(scope, ids)))
            : Task.CompletedTask;

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId)>();
        await using (var command = view.Command("""
            select l.id,l.reference,l.customer_id from loads l where l.id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string));
        }
        var customers = (await view.Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct(StringComparer.Ordinal).ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(c => c.Id, c => c.Name);
        var visits = await view.ReadVisits(loads.Select(l => l.Id).ToArray(),
            loads.ToDictionary(l => l.Id,
                l => l.CustomerId is string id && customers.ContainsKey(id) ? id : null));
        var documents = loads.Select(l => new RouteDocument(l.Id, l.Reference,
            l.CustomerId is string id ? customers.GetValueOrDefault(id) : null,
            visits[l.Id].ToArray())).ToArray();
        await view.Write(scope, ids, documents);
    }
}

public sealed class Search : ISearch
{
    readonly LoadView view;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        view = new(sql, db, name, size);
    }

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync(Replace);
    public Task<Document?> GetAsync(string id) => view.GetAsync<Document>(id);

    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(async scope =>
    {
        Task Refresh(string[] ids) => Replace(scope, ids);
        object? change = after ?? before;
        if (LoadView.IsRouteChange(change))
        {
            await view.RefreshRouteChanges(before, after, Refresh);
            return;
        }

        object?[] images = [before, after];
        string query;
        object[] args;
        switch (change)
        {
            case Shipment:
                await view.RefreshRoots(images.OfType<Shipment>().Select(s => s.LoadId), Refresh);
                break;
            case TrackingEvent:
                await view.RefreshRoots(images.OfType<TrackingEvent>().Select(e => e.LoadId), Refresh);
                break;
            case AccountManager m:
                await view.RefreshOwners(m.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """, Refresh);
                break;
            case Carrier c:
                await view.RefreshOwners(c.Id, "select id from loads where carrier_id=$1 and id>$2 order by id limit $3", Refresh);
                break;
            case Profile profile:
                await view.RefreshOwners(profile.Id, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, Refresh);
                break;
            case Preferences prefs:
                await view.RefreshOwners(prefs.Id, """
                    select l.id from loads l join customers c on c.id=l.customer_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """, Refresh);
                break;
            case EquipmentAssignment:
                await view.RefreshRoots(images.OfType<EquipmentAssignment>().Select(a => a.LoadId), Refresh);
                break;
            case Equipment or EquipmentType:
                var units = change is EquipmentType
                    ? "select id from equipment where type_id=$1" : "select $1::text";
                query = $"""
                    with units(id) as ({units})
                    select id as root from loads where equipment_id in (select id from units) and id>$2
                    union select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units) and a.load_id>$2
                    order by root limit $3
                    """;
                args = [change is Equipment e ? e.Id : ((EquipmentType)change).Id];
                await view.RefreshOwners(query, args, Refresh);
                break;
            case DispatchNote:
                query = """
                    select distinct s.load_id from shipments s join loads l on l.id=s.load_id
                    where s.id=any($1) and s.load_id>$2 order by s.load_id limit $3
                    """;
                await view.RefreshOwners(query, [images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray()], Refresh);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
    });

    sealed record PrimaryUnit(string Id, string? TypeName);
    sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    async Task<EquipmentPage> Units(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string> primary)
    {
        var assignments = await view.Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1)
            """, ids, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await view.Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await view.Read("select id,name from equipment_types where id=any($1)",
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
        await using var command = view.Command("""
            select l.id,l.reference,l.carrier_id,l.customer_id,l.equipment_id
            from loads l where l.id=any($1)
            """, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                roots.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string, rows[4] as string));
            }
        }
        var carriers = (await view.Read("select id,name from carriers where id=any($1)",
            roots.Select(l => l.Carrier).OfType<string>().Distinct().ToArray(),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await view.Read("select id,name,external_reference,manager_id from customers where id=any($1)",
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
        var managerNames = (await view.Read("""
            select id,name from account_managers where id=any($1)
            """, managers.Values.Distinct().ToArray(),
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var units = await Units(owners, roots.Where(l => l.Equipment != null)
            .ToDictionary(l => l.Id, l => l.Equipment!));
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName));
        var visits = await view.ReadVisits(owners, loads.ToDictionary(l => l.Id, l => l.CustomerId));
        Task<(string Owner, Item Value)[]> Items(string table, string ownerColumn, string[] keys) =>
            view.Read($"select {ownerColumn},id,name from {table} where {ownerColumn}=any($1) order by id",
                keys, r => (r.GetString(0), new Item(r.GetString(1), r.GetString(2))));
        var shipmentRows = await Items("shipments", "load_id", owners);
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Value.Id, s => s.Owner);
        var shipments = shipmentRows.ToLookup(s => s.Owner, s => s.Value);
        var events = (await Items("tracking_events", "load_id", owners)).ToLookup(e => e.Owner, e => e.Value);
        var notes = (await Items("dispatch_notes", "shipment_id", shipmentOwners.Keys.ToArray()))
            .ToLookup(n => shipmentOwners[n.Owner], n => n.Value);
        var preferences = await view.Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await view.Names("profiles", loads.Select(l => l.CarrierId));
        var documents = loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            primary.GetValueOrDefault(l.Id),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(), l.External
            , managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null
            , extra[l.Id].ToArray()
        )).ToArray();
        await view.Write(scope, ids, documents);
    }
}
