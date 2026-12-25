using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    : Store<Document>(sql, db, name, size), ISearch;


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

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        var scope = await Published();

        if (await RefreshDerived(before, after, ids => Replace(scope, ids)))
        {
            await change.CommitAsync();
            return;
        }
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Shipment or TrackingEvent
                or DispatchNote
                :
                var ids = new object?[] { before, after }.OfType<object>().Select(Owner).Distinct();
                foreach (var batch in ids.Chunk(size))
                    await Replace(scope, batch);
                break;
            case EquipmentType t:
                await RefreshOwners(scope, t.Id, """
                    select id from (
                        select l.id from equipment e join loads l on l.equipment_id=e.id where e.type_id=$1
                        union
                        select l.id from equipment e join equipment_assignments a on a.equipment_id=e.id
                        join loads l on l.id=a.load_id where e.type_id=$1) r
                    where id>$2 order by id limit $3
                    """);
                break;
            case Equipment e:
                await RefreshOwners(scope, e.Id, """
                    select id from (
                        select l.id from loads l where l.equipment_id=$1
                        union
                        select l.id from equipment_assignments a join loads l on l.id=a.load_id where a.equipment_id=$1) r
                    where id>$2 order by id limit $3
                    """);
                break;
            case EquipmentAssignment:
                var movedOwners = new object?[] { before, after }.OfType<EquipmentAssignment>()
                    .Select(a => a.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var batch in movedOwners.Chunk(size))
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
        Stop s => s.LoadId,
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        DispatchNote n => n.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshOwners(Guid scope, string key, string query)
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

    async Task Replace(Guid scope, string[] ids)
    {
        const string roots = """
            select l.id,l.reference,c.id,c.name,u.id,u.name,u.external_reference
            """ +
            ",u.manager_id,l.equipment_id " +
            " from loads l left join carriers c on c.id=l.carrier_id left join customers u on u.id=l.customer_id " +
            "where l.id=any($1)";
        var loads = new List<(string Id, string Reference, string? CarrierId, string? Carrier,
            string? CustomerId, string? Customer, string? External)>();
        Dictionary<string, string> managers = [];
        Dictionary<string, string?> primary = [];
        await using var command = Command(roots, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string,
                    rows[4] as string, rows[5] as string, rows[6] as string));
                if (rows[7] is string manager) managers[rows.GetString(0)] = manager;
                primary[rows.GetString(0)] = rows[8] as string;
            }
        }
        var owners = loads.Select(l => l.Id).ToArray();
        var managerNames = (await Read("""
            select id,name from account_managers where id=any($1)
            """, managers.Values.Distinct().ToArray(),
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var visits = await ReadVisits(owners);
        var assigned = (await Read("""
            select a.load_id,a.id,a.equipment_id from equipment_assignments a
            join loads l on l.id=a.load_id where a.load_id=any($1)
            """, owners, r => (Owner: r.GetString(0), Id: r.GetString(1), Equipment: r.GetString(2))))
            .OrderBy(a => a.Id, StringComparer.Ordinal).ToArray();
        var unitKeys = primary.Values.OfType<string>().Concat(assigned.Select(a => a.Equipment)).Distinct().ToArray();
        var unitTypes = (await Read("select id,type_id from equipment where id=any($1)", unitKeys,
            r => (Id: r.GetString(0), Type: r.GetString(1)))).ToDictionary(e => e.Id, e => e.Type);
        var typeNames = (await Read("select id,name from equipment_types where id=any($1)",
            unitTypes.Values.Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? TypeOf(string? equipment) => equipment != null && unitTypes.TryGetValue(equipment, out var t)
            ? typeNames.GetValueOrDefault(t) : null;
        var additional = assigned.ToLookup(a => a.Owner,
            a => new AssignedUnit(a.Id, a.Equipment, TypeOf(a.Equipment)));
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1)",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .OrderBy(x => x.Value.Id, StringComparer.Ordinal).ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = await Items("dispatch_notes");
        var preferences = await Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Select(l => l.CarrierId));
        await Save(scope, ids, loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            TypeOf(primary.GetValueOrDefault(l.Id)),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(), l.External
            , managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null
            , additional[l.Id].ToArray()
        )));
    }

    async Task<ILookup<string, Visit>> ReadVisits(string[] owners)
    {
        return (await Visits(owners)).ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, s.FacilityName));
    }

    async Task Save<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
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

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    const string Visible = "";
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
        return stops.Select(s => new VisitRow(s.Id, s.Owner, s.Sequence,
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
                    .Select(s => s.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var page in owners.Chunk(size)) await refresh(page);
                return true;
            case Facility f:
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$1" + Visible;
                args = [f.Id];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct l.id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($1::text[]) p(k)
                      on (c.id,s.facility_id)=(split_part(p.k,chr(1),1),split_part(p.k,chr(1),2))
                    where true
                    """ + Visible;
                args = [pairs.Select(a => a.CustomerId + "\u0001" + a.FacilityId).Distinct().ToArray()];
                break;
            default:
                return false;
        }
        var cursor = "";
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>$2 order by root limit $3",
                [.. args, cursor, size]);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }
}
