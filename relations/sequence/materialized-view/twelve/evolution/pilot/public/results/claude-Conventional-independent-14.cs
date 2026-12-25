using System.Text.Json;
using MongoDB.Driver;
using Npgsql;
using MongoDB.Bson;

public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<Document>(sql, db, name, size), ISearch
{
    protected override Task Replace(Guid scope, string[] ids) => ReplaceMain(scope, ids);
}

public sealed class RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<RouteDocument>(sql, db, name, size)
{
    protected override Task<bool> Handles<T>(T? before, T? after) where T : class =>
        Task.FromResult((after ?? before) is Load or Customer or Stop or Facility or FacilityAlias);

    protected override async Task Dispatch<T>(Guid scope, T? before, T? after) where T : class
    {
        if (await RefreshDerived(before, after, ids => Replace(scope, ids))) return;
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer c:
                await RefreshOwners(scope, c.Id,
                    "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
        }
    }

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? Customer)>();
        await using (var command = Command("""
            select l.id,l.reference,u.name from loads l left join customers u on u.id=l.customer_id
            where l.id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string));
        var visits = (await Visits(loads.Select(l => l.Id).ToArray()))
            .ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, s.FacilityName));
        await Save(scope, ids, loads.Select(l =>
            new RouteDocument(l.Id, l.Reference, l.Customer, visits[l.Id].ToArray())));
    }
}


public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize)
    : Inputs(connection, database, pageSize) where TResult : class
{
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

    public async Task<TResult?> GetAsync(string id)
    {
        var body = await Command("select body from documents where scope=$1 and root=$2", await Published(), id)
            .ExecuteScalarAsync();
        return body is string json ? JsonSerializer.Deserialize<TResult>(json) : null;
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

    protected virtual Task<bool> Handles<T>(T? before, T? after) where T : class => Task.FromResult(true);

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (!await Handles(before, after)) return;
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();
        await Dispatch(scope, before, after);
        await change.CommitAsync();
    }

    protected abstract Task Replace(Guid scope, string[] ids);

    protected virtual async Task Dispatch<T>(Guid scope, T? before, T? after) where T : class
    {
        if (await RefreshDerived(before, after, ids => Replace(scope, ids)))
            return;
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent
                :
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

        Task Direct(string column, string id) => RefreshOwners(scope, id,
            $"select id from loads where {column}=$1 and id>$2 order by id limit $3");
    }

    static string Owner(object row) => row switch
    {
        Stop s => s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    protected async Task RefreshOwners(Guid scope, string key, string query)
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

    protected async Task ReplaceMain(Guid scope, string[] ids)
    {
        const string roots = """
            select l.id,l.reference,c.id,c.name,u.id,u.name,u.external_reference
            """ +
            ",u.manager_id " +
            " from loads l left join carriers c on c.id=l.carrier_id left join customers u on u.id=l.customer_id " +
            "where l.id=any($1)";
        var loads = new List<(string Id, string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? External)>();
        Dictionary<string, string> managers = [];
        await using var command = Command(roots, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string,
                    rows[4] as string, rows[5] as string, rows[6] as string));
                if (rows[7] is string manager) managers[rows.GetString(0)] = manager;
            }
        }
        var owners = loads.Select(l => l.Id).ToArray();
        var managerNames = (await Read("""
            select id,name from account_managers where id=any($1)
            """, managers.Values.Distinct().ToArray(),
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var units = await Units(owners);
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName));
        var visits = await ReadVisits(owners);
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .OrderBy(x => x.Value.Id, StringComparer.Ordinal).ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = (await Notes(owners)).OrderBy(n => n.Id, StringComparer.Ordinal).ToLookup(n => n.LoadId, n => new Item(n.Id, n.Name));
        var preferences = await Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Select(l => l.CarrierId));
        await Save(scope, ids, loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            primary.GetValueOrDefault(l.Id),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(), l.External
            , managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null
            , extra[l.Id].ToArray()
        )));
    }

    async Task<ILookup<string, Visit>> ReadVisits(string[] owners)
    {
        return (await Visits(owners)).ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, s.FacilityName));
    }

    protected async Task Save<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents (scope, root, body) select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}

// Application code included in both submissions. SQL readers cap each logical
// source before assembly, including when more than one path needs its keys.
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

    protected async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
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

    protected async Task<Dictionary<string, string?>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<BsonDocument>(collection)
            .Find(Builders<BsonDocument>.Filter.In("_id", ids)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(d => d["_id"].AsString,
            d => d.TryGetValue("Name", out var n) && n.IsString ? n.AsString : null);
    }

    const string Visible = " and not s.cancelled";
    protected sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

    protected async Task<VisitRow[]> Visits(IReadOnlyList<string> ids)
    {
        var stops = await Read("""
            select s.id,s.load_id,s.sequence,s.facility_id,c.id
            from stops s join loads l on l.id=s.load_id left join customers c on c.id=l.customer_id
            where s.load_id=any($1)
            """ + Visible + " order by s.sequence,s.id", ids,
            r => (Id:r.GetString(0), Owner:r.GetString(1), Sequence:r.GetInt32(2),
                  Facility:r.GetString(3), Customer:r[4] as string));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal).Select(s => new VisitRow(s.Id, s.Owner, s.Sequence,
            s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                ? alias : names.GetValueOrDefault(s.Facility))).ToArray();
    }

    // Resolve changes whose effective keys depend on filtering, a composite
    // relationship or a union of paths. The caller owns the whole transaction.
    protected async Task<bool> RefreshDerived<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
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
                foreach (var page in owners.Chunk(size)) await refresh(page);
                return true;
            case Facility f:
                query = "select distinct s.load_id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$3" + Visible;
                args = [f.Id];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct s.load_id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($3::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + Visible;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct().Chunk(size))
                    await refresh(page);
                return true;
            case Equipment or EquipmentType:
                var units = change is EquipmentType
                    ? "select id from equipment where type_id=$3" : "select $3::text";
                query = $"""
                    with units(id) as ({units})
                    select id as root from loads where equipment_id in (select id from units)
                    union select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units)
                    """;
                args = [change is Equipment e ? e.Id : ((EquipmentType)change).Id];
                break;
            case DispatchNote:
                query = "select distinct s.load_id as root from shipments s join loads l on l.id=s.load_id where s.id=any($3)";
                args = [images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray()];
                break;
            default:
                return false;
        }
        var cursor = "";
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>$1 order by root limit $2",
                [cursor, size, .. args]);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }
    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    protected sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    protected async Task<EquipmentPage> Units(IReadOnlyList<string> ids)
    {
        // A left join keeps primary keys even for loads without assignments.
        // Limit the assignment source before the join, independently of root count.
        if (ids.Count == 0) return new([], []);
        await using var command = Command("""
            select l.id,l.equipment_id,a.id,a.equipment_id from loads l left join
              (select * from equipment_assignments where load_id=any($1) limit 101) a on a.load_id=l.id
            where l.id=any($1)
            """, (object)ids.ToArray());
        Dictionary<string,string> primary = [];
        List<EquipmentAssignment> assignments = [];
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                if (rows[1] is string unit) primary[rows.GetString(0)] = unit;
                if (rows[2] is not string id) continue;
                if (assignments.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
                assignments.Add(new(id, rows.GetString(0), rows.GetString(3)));
            }
        }
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        return new(primary.Select(p => new PrimaryUnit(p.Key, Name(p.Value))).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, Name(a.EquipmentId))).ToArray());
    }
    protected sealed record NoteRow(string Id, string LoadId, string Name);
    protected Task<NoteRow[]> Notes(IReadOnlyList<string> ids) => Read("""
        select n.id,s.load_id,n.name from dispatch_notes n join shipments s on s.id=n.shipment_id
        where s.load_id=any($1) order by n.id
        """, ids, r => new NoteRow(r.GetString(0), r.GetString(1), r.GetString(2)));
}
