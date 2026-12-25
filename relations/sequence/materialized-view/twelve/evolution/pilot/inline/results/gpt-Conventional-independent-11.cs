using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    readonly NpgsqlConnection sql;
    readonly IMongoDatabase db;
    readonly string name;
    readonly int size;

    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.db = db;
        this.name = name;
        this.size = size;
    }

    public async Task InitializeAsync()
    {
        await using var command = Command("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text, body jsonb not null,
                primary key(scope,root));
            """);
        await command.ExecuteNonQueryAsync();
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return (await command.ExecuteScalarAsync()) switch
        {
            null => throw new InvalidOperationException("No published view."),
            string json => JsonSerializer.Deserialize<Document>(json),
            _ => null
        };
    }

    public async Task BackfillAsync()
    {
        Guid scope;
        string cursor;
        await using (var start = Command("""
            insert into builds(name,last_root) values($1,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, name))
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
        await Execute("delete from builds where name=$1 and last_root is null", name);
        await Execute("update builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync();
        await using var published = Command("select id from builds where name=$1 and last_root is null", name);
        if (await published.ExecuteScalarAsync() is not Guid scope)
            throw new InvalidOperationException("No published view.");

        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Stop or Shipment or TrackingEvent or DispatchNote or EquipmentAssignment:
                var owners = new object?[] { before, after }.OfType<object>()
                    .Select(Owner).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal);
                foreach (var batch in owners.Chunk(size))
                    await Replace(scope, batch);
                break;
            case Facility facility:
                await RefreshOwners(scope, facility.Id, """
                    select distinct s.load_id from stops s join loads l on l.id=s.load_id
                    where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
                    """);
                break;
            case FacilityAlias:
                var changedPairs = new object?[] { before, after }.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var existingFacilities = await Names("facilities", changedPairs.Select(p => p.FacilityId));
                var pairs = changedPairs.Where(p => existingFacilities.ContainsKey(p.FacilityId)).ToArray();
                if (pairs.Length > 0)
                    await RefreshOwners(scope, pairs.Select(p => p.CustomerId).ToArray(), """
                        select distinct s.load_id from stops s join loads l on l.id=s.load_id
                        join customers c on c.id=l.customer_id
                        join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                        where s.load_id>$2 order by s.load_id limit $3
                        """, (object)pairs.Select(p => p.FacilityId).ToArray());
                break;
            case EquipmentType type:
                await RefreshOwners(scope, type.Id, """
                    select root from (
                        select l.id as root from equipment e join loads l on l.equipment_id=e.id
                        where e.type_id=$1 and l.id>$2
                        union
                        select l.id as root from equipment e
                        join equipment_assignments a on a.equipment_id=e.id
                        join loads l on l.id=a.load_id
                        where e.type_id=$1 and a.load_id>$2
                    ) owners order by root limit $3
                    """);
                break;
            case Equipment equipment:
                await RefreshOwners(scope, equipment.Id, """
                    select root from (
                        select id as root from loads where equipment_id=$1 and id>$2
                        union
                        select l.id as root from equipment_assignments a join loads l on l.id=a.load_id
                        where a.equipment_id=$1 and a.load_id>$2
                    ) owners order by root limit $3
                    """);
                break;
            case AccountManager manager:
                await RefreshOwners(scope, manager.Id, """
                    select l.id from customers c join loads l on l.customer_id=c.id
                    where c.manager_id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Carrier carrier:
                await Direct("carrier_id", carrier.Id);
                break;
            case Customer customer:
                await Direct("customer_id", customer.Id);
                break;
            case Profile profile:
                await RefreshOwners(scope, profile.Id, """
                    select l.id from loads l join carriers c on c.id=l.carrier_id
                    where c.id=$1 and l.id>$2 order by l.id limit $3
                    """);
                break;
            case Preferences preferences:
                await RefreshOwners(scope, preferences.Id, """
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
        EquipmentAssignment a => a.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    async Task RefreshOwners(Guid scope, object key, string query, params object[] extra)
    {
        var cursor = "";
        while (true)
        {
            var ids = await Keys(query, [key, cursor, size, .. extra]);
            if (ids.Length == 0)
                return;
            await Replace(scope, ids);
            cursor = ids[^1];
        }
    }

    async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        await using (var command = Command("""
            select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)
            """, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1),
                    rows[2] as string, rows[3] as string, rows[4] as string));
        }

        var owners = loads.Select(l => l.Id).ToArray();
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            DistinctIds(loads.Select(l => l.CarrierId)),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await Read("""
            select id,name,external_reference,manager_id from customers where id=any($1)
            """, DistinctIds(loads.Select(l => l.CustomerId)),
            r => new Customer(r.GetString(0), r.GetString(1), r[2] as string, r[3] as string)))
            .ToDictionary(c => c.Id);
        var managerNames = (await Read("select id,name from account_managers where id=any($1)",
            DistinctIds(customers.Values.Select(c => c.ManagerId)),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);

        var assignments = await Read("""
            select id,load_id,equipment_id from equipment_assignments where load_id=any($1) order by id
            """, owners, r => new EquipmentAssignment(r.GetString(0), r.GetString(1), r.GetString(2)));
        var equipmentKeys = DistinctIds(loads.Select(l => l.EquipmentId)
            .Concat(assignments.Select(a => a.EquipmentId)));
        var equipment = (await Read("select id,type_id from equipment where id=any($1)",
            equipmentKeys, r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var typeNames = (await Read("select id,name from equipment_types where id=any($1)",
            DistinctIds(equipment.Values.Select(e => e.TypeId)),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? TypeName(string? equipmentId) =>
            Lookup(typeNames, Lookup(equipment, equipmentId)?.TypeId);
        var additional = assignments.ToLookup(a => a.LoadId,
            a => new AssignedUnit(a.Id, a.EquipmentId, TypeName(a.EquipmentId)));

        var visits = await Visits(owners, loads.ToDictionary(l => l.Id, l => Lookup(customers, l.CustomerId)?.Id));
        async Task<ILookup<string, Item>> Items(string table) =>
            (await Read($"select load_id,id,name from {table} where load_id=any($1) order by id",
                owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
                .ToLookup(x => x.Owner, x => x.Value);
        var shipments = await Items("shipments");
        var events = await Items("tracking_events");
        var notes = await Items("dispatch_notes");
        var preferences = await Names("preferences", customers.Keys);
        var profiles = await Names("profiles", carriers.Keys);

        var documents = loads.Select(l =>
        {
            var carrier = Lookup(carriers, l.CarrierId);
            var customer = Lookup(customers, l.CustomerId);
            return new Document(l.Id, l.Reference, carrier?.Name, customer?.Name, TypeName(l.EquipmentId),
                Lookup(preferences, customer?.Id), Lookup(profiles, carrier?.Id),
                visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(),
                notes[l.Id].ToArray(), customer?.ExternalReference, Lookup(managerNames, customer?.ManagerId),
                additional[l.Id].ToArray());
        });
        await Execute("delete from documents where scope=$1 and root=any($2)", scope, ids);
        if (loads.Count > 0)
            await Execute("""
                INSERT INTO documents (scope,root,body)
                select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
                """, scope, JsonSerializer.Serialize(documents));
    }

    async Task<ILookup<string, Visit>> Visits(IReadOnlyList<string> ids,
        IReadOnlyDictionary<string, string?> matchedCustomers)
    {
        var stops = await Read("""
            select id,load_id,sequence,facility_id from stops
            where load_id=any($1) order by sequence,id
            """, ids, r => (Id: r.GetString(0), Owner: r.GetString(1), Sequence: r.GetInt32(2),
                Facility: r.GetString(3), Customer: matchedCustomers[r.GetString(1)]));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer: s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.ToLookup(s => s.Owner, s => new Visit(s.Id, s.Sequence,
            s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                ? alias : names.GetValueOrDefault(s.Facility)));
    }

    static TValue? Lookup<TValue>(Dictionary<string, TValue> values, string? key) where TValue : class =>
        key == null ? null : values.GetValueOrDefault(key);

    static string[] DistinctIds(IEnumerable<string?> keys) =>
        keys.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = DistinctIds(keys);
        if (ids.Length == 0)
            return [];
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100)
            throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    NpgsqlCommand Command(string query, params object[] values)
    {
        var command = new NpgsqlCommand(query, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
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

    async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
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
}
