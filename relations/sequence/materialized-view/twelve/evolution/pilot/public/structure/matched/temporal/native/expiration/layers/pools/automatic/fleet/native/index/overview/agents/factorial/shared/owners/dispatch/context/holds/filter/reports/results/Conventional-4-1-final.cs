using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed partial record Document
{
    public IReadOnlyList<PoolSummary> EquipmentPools => AdditionalEquipment
        .GroupBy(a => a.Pool, StringComparer.Ordinal)
        .OrderBy(g => g.Key is null)
        .ThenBy(g => g.Key, StringComparer.Ordinal)
        .Select(g => new PoolSummary(
            g.Key,
            g.Count(),
            g.Select(a => a.EquipmentId).Distinct(StringComparer.Ordinal).Count(),
            g.Select(a => a.TypeName).OfType<string>().Distinct(StringComparer.Ordinal).Count(),
            g.Count(a => a.TypeName is null)))
        .ToArray();
}

public sealed class FleetPools
{
    private readonly record struct PoolKey(string? Name);
    private readonly record struct DispatchKey(string? Carrier, string? Pool);
    private sealed record LoadContribution(AssignedUnit[] Assignments, string? Carrier, bool DispatchEligible);

    private sealed class PoolTotals
    {
        public int Assignments;
        public int Unnamed;
        public int Loads;
        public readonly int[] SharedUnits = new int[3];
        // Each unit's count is the number of contributing loads in this pool.
        public readonly Dictionary<string, int> Units = new(StringComparer.Ordinal);
        public readonly Dictionary<string, int> NamedTypes = new(StringComparer.Ordinal);
    }

    private sealed class DispatchTotals
    {
        public int Loads;
        public int UnnamedAssignments;
        public readonly int[] SharedUnnamedUnits = new int[3];
        // Count each eligible load once per unnamed unit within the group.
        public readonly Dictionary<string, int> UnnamedUnits = new(StringComparer.Ordinal);
    }

    private readonly Dictionary<string, LoadContribution> loads = new(StringComparer.Ordinal);
    private readonly Dictionary<PoolKey, PoolTotals> pools = new();
    private readonly Dictionary<DispatchKey, DispatchTotals> dispatchGroups = new();

    public void Replace(string loadId, Document? current)
    {
        // Own the detail buffer because the caller can reuse its collection.
        var contributions = current?.AdditionalEquipment.ToArray();
        var seenPools = new HashSet<PoolKey>();
        var seenUnits = new HashSet<(PoolKey Pool, string EquipmentId)>();

        if (loads.Remove(loadId, out var previous))
        {
            foreach (var assignment in previous.Assignments)
            {
                var key = new PoolKey(assignment.Pool);
                Remove(assignment, seenPools.Add(key), seenUnits.Add((key, assignment.EquipmentId)));
            }
            UpdateDispatch(previous, adding: false);
        }

        if (contributions is null || contributions.Length == 0)
            return;

        var contribution = new LoadContribution(contributions, current!.CarrierName, current.Stops.Count >= 2);
        loads.Add(loadId, contribution);
        seenPools.Clear();
        seenUnits.Clear();
        foreach (var assignment in contributions)
        {
            var key = new PoolKey(assignment.Pool);
            Add(assignment, seenPools.Add(key), seenUnits.Add((key, assignment.EquipmentId)));
        }
        UpdateDispatch(contribution, adding: true);
    }

    public IReadOnlyList<PoolSummary> Snapshot() => pools
        .OrderBy(pair => pair.Key.Name is null)
        .ThenBy(pair => pair.Key.Name, StringComparer.Ordinal)
        .Select(pair => new PoolSummary(pair.Key.Name, pair.Value.Assignments,
            pair.Value.Units.Count, pair.Value.NamedTypes.Count, pair.Value.Unnamed))
        .ToArray();

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention() => Contention(2);

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention(int minimumLoads)
    {
        if (minimumLoads is < 2 or > 4)
            throw new ArgumentOutOfRangeException(nameof(minimumLoads));

        return pools
            .OrderBy(pair => pair.Key.Name is null)
            .ThenBy(pair => pair.Key.Name, StringComparer.Ordinal)
            .Select(pair => (pair.Key.Name, pair.Value.Loads, pair.Value.SharedUnits[minimumLoads - 2]))
            .ToArray();
    }

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch() => Dispatch(2);

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch(int minimumLoads)
    {
        if (minimumLoads is < 2 or > 4)
            throw new ArgumentOutOfRangeException(nameof(minimumLoads));

        return dispatchGroups
            .OrderBy(pair => pair.Key.Carrier is null)
            .ThenBy(pair => pair.Key.Carrier, StringComparer.Ordinal)
            .ThenBy(pair => pair.Key.Pool is null)
            .ThenBy(pair => pair.Key.Pool, StringComparer.Ordinal)
            .Select(pair => (pair.Key.Carrier, pair.Key.Pool, pair.Value.Loads,
                pair.Value.UnnamedAssignments, pair.Value.SharedUnnamedUnits[minimumLoads - 2]))
            .ToArray();
    }

    private void UpdateDispatch(LoadContribution contribution, bool adding)
    {
        if (!contribution.DispatchEligible)
            return;

        var seenPools = new HashSet<PoolKey>();
        var seenUnnamedUnits = new HashSet<(PoolKey Pool, string EquipmentId)>();
        int delta = adding ? 1 : -1;
        foreach (var assignment in contribution.Assignments)
        {
            if (assignment.HoldReason is not null)
                continue;

            var pool = new PoolKey(assignment.Pool);
            var key = new DispatchKey(contribution.Carrier, assignment.Pool);
            if (!dispatchGroups.TryGetValue(key, out var totals))
            {
                totals = new DispatchTotals();
                dispatchGroups.Add(key, totals);
            }

            if (seenPools.Add(pool))
                totals.Loads += delta;
            if (assignment.TypeName is not null)
                continue;

            totals.UnnamedAssignments += delta;
            if (!seenUnnamedUnits.Add((pool, assignment.EquipmentId)))
                continue;

            UpdateSharing(totals.UnnamedUnits, totals.SharedUnnamedUnits, assignment.EquipmentId, adding);
        }

        if (!adding)
        {
            foreach (var pool in seenPools)
            {
                var key = new DispatchKey(contribution.Carrier, pool.Name);
                if (dispatchGroups[key].Loads == 0)
                    dispatchGroups.Remove(key);
            }
        }
    }

    private void Add(AssignedUnit assignment, bool firstPool, bool firstUnit)
    {
        var key = new PoolKey(assignment.Pool);
        if (!pools.TryGetValue(key, out var totals))
        {
            totals = new PoolTotals();
            pools.Add(key, totals);
        }

        totals.Assignments++;
        if (firstPool)
            totals.Loads++;
        if (firstUnit)
            UpdateSharing(totals.Units, totals.SharedUnits, assignment.EquipmentId, adding: true);
        if (assignment.TypeName is string name)
            Increment(totals.NamedTypes, name);
        else
            totals.Unnamed++;
    }

    private void Remove(AssignedUnit assignment, bool firstPool, bool firstUnit)
    {
        var key = new PoolKey(assignment.Pool);
        var totals = pools[key];
        totals.Assignments--;
        if (firstPool)
            totals.Loads--;
        if (firstUnit)
            UpdateSharing(totals.Units, totals.SharedUnits, assignment.EquipmentId, adding: false);
        if (assignment.TypeName is string name)
            Decrement(totals.NamedTypes, name);
        else
            totals.Unnamed--;

        if (totals.Assignments == 0)
            pools.Remove(key);
    }

    // A single load addition or removal can cross only one sharing threshold.
    // Units above four loads remain counted at all three levels.
    private static void UpdateSharing(Dictionary<string, int> counts, int[] shared,
        string equipmentId, bool adding)
    {
        if (adding)
        {
            int count = counts.GetValueOrDefault(equipmentId) + 1;
            counts[equipmentId] = count;
            if (count is >= 2 and <= 4)
                shared[count - 2]++;
        }
        else
        {
            int count = counts[equipmentId];
            if (count is >= 2 and <= 4)
                shared[count - 2]--;
            Decrement(counts, equipmentId);
        }
    }

    private static void Increment(Dictionary<string, int> counts, string key)
    {
        counts[key] = counts.GetValueOrDefault(key) + 1;
    }

    private static void Decrement(Dictionary<string, int> counts, string key)
    {
        int count = counts[key] - 1;
        if (count == 0)
            counts.Remove(key);
        else
            counts[key] = count;
    }
}

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override bool SupportsChange(object? change) => change is not (DispatchLabel or LabelEdition or DispatchName);

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var roots = new List<(string Id, string Reference, string? Carrier, string? Customer, string? Equipment)>();
        await using var command = Command("""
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
        var carriers = (await Read("select id,name from carriers where id=any($1)",
            roots.Select(l => l.Carrier).OfType<string>().Distinct().ToArray(),
            r => new Carrier(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var customers = (await Read("select id,name,external_reference,manager_id from customers where id=any($1)",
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
        var managerNames = (await Read("""
            select id,name from account_managers where id=any($1)
            """, managers.Values.Distinct().ToArray(),
            r => (Id:r.GetString(0), Name:r.GetString(1)))).ToDictionary(m => m.Id, m => m.Name);
        var units = await Units(owners, roots.Where(l => l.Equipment != null)
            .ToDictionary(l => l.Id, l => l.Equipment!));
        var primary = units.Primary.ToDictionary(p => p.Id, p => p.TypeName);
        var extra = units.Extra.ToLookup(e => e.LoadId, e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName, e.Pool, e.HoldReason));
        var visits = await ReadVisits(owners, loads.ToDictionary(l => l.Id, l => l.CustomerId));
        Task<(string Owner, Item Value)[]> Items(string table) =>
            Read($"select load_id,id,name from {table} where load_id=any($1) order by id collate \"C\"",
                owners, r => (r.GetString(0), new Item(r.GetString(1), r.GetString(2))));
        var shipmentRows = await Items("shipments");
        var shipments = shipmentRows.ToLookup(x => x.Owner, x => x.Value);
        var shipmentOwners = shipmentRows.ToDictionary(x => x.Value.Id, x => x.Owner);
        var events = (await Items("tracking_events")).ToLookup(x => x.Owner, x => x.Value);
        var notes = (await Read("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1) order by id collate "C"
            """, shipmentOwners.Keys.ToArray(), r => (Owner: shipmentOwners[r.GetString(0)],
            Value: new Item(r.GetString(1), r.GetString(2))))).ToLookup(x => x.Owner, x => x.Value);
        var preferences = await Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Select(l => l.CarrierId));
        await Save(scope, ids, loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            primary.GetValueOrDefault(l.Id),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(),
            l.External, managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null,
            extra[l.Id].ToArray())));
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override bool UseRouteVisibility => true;

    protected override bool SupportsChange(object? change) =>
        change is Load or Customer or Stop or Facility or FacilityAlias or DispatchLabel or LabelEdition or DispatchName;

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId, string? ManifestEdition)>();
        await using var command = Command("""
            select l.id,l.reference,l.customer_id,l.manifest_edition from loads l where l.id=any($1)
            """, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string));
        }

        var customers = (await Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => new Item(r.GetString(0), r.GetString(1)))).ToDictionary(c => c.Id);
        var matchedCustomers = loads.ToDictionary(l => l.Id, l =>
            l.CustomerId is string key ? customers.GetValueOrDefault(key) : null);
        var visits = await ReadVisits(loads.Select(l => l.Id).ToArray(),
            matchedCustomers.ToDictionary(pair => pair.Key, pair => pair.Value?.Id),
            loads.ToDictionary(l => l.Id, l => l.ManifestEdition));
        await Save(scope, ids, loads.Select(l => new RouteDocument(l.Id, l.Reference,
            matchedCustomers[l.Id]?.Name, visits[l.Id].ToArray())));
    }
}

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize)
    : Inputs(connection, database, pageSize) where TResult : class
{
    public async Task InitializeAsync()
    {
        await using var command = Command("""
            create table if not exists builds(
                id uuid primary key default gen_random_uuid(), name text collate "C" not null, last_root text);
            create unique index if not exists build_state on builds(name,(last_root is null));
            create table if not exists documents(
                scope uuid references builds on delete cascade, root text collate "C", body jsonb not null,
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

    public async Task<TResult?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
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
            await using var checkpoint = Command("update builds set last_root=$2 where id=$1", scope, cursor);
            await checkpoint.ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await using var retire = Command("delete from builds where name=$1 and last_root is null", name);
        await retire.ExecuteNonQueryAsync();
        await using var activate = Command("update builds set last_root=null where id=$1", scope);
        await activate.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if (!SupportsChange(after ?? before))
            return;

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

    protected virtual bool SupportsChange(object? change) => true;

    protected abstract Task Replace(Guid scope, string[] ids);

    protected async Task<ILookup<string, Visit>> ReadVisits(string[] owners,
        IReadOnlyDictionary<string, string?> customers, IReadOnlyDictionary<string, string?>? editions = null)
    {
        return (await Visits(owners, customers, editions)).ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, s.FacilityName));
    }

    protected async Task Save(Guid scope, string[] ids, IEnumerable<TResult> documents)
    {
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents (scope,root,body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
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
        var filter = Builders<Item>.Filter.In(i => i.Id, ids);
        var rows = await db.GetCollection<Item>(collection).Find(filter).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    protected virtual bool UseRouteVisibility => false;

    string VisibleStopPredicate => UseRouteVisibility ? "not s.route_hidden" : "not s.cancelled";

    protected sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

    protected async Task<VisitRow[]> Visits(IReadOnlyList<string> ids,
        IReadOnlyDictionary<string, string?> customers, IReadOnlyDictionary<string, string?>? editions)
    {
        var labelColumn = UseRouteVisibility ? "s.dispatch_label_id" : "null::text";
        var dispatchTimeColumn = UseRouteVisibility ? "s.dispatch_at" : "null::bigint";
        var stops = await Read($"""
            select s.id,s.load_id,s.sequence,s.facility_id,{labelColumn},{dispatchTimeColumn}
            from stops s
            where s.load_id=any($1) and {VisibleStopPredicate}
            order by s.sequence,s.id collate "C"
            """, ids,
            r => (Id:r.GetString(0), Owner:r.GetString(1), Sequence:r.GetInt32(2),
                  Facility:r.GetString(3), Customer:customers[r.GetString(1)], Label:r[4] as string,
                  DispatchAt:r.IsDBNull(5) ? (long?)null : r.GetInt64(5)));
        var dispatchPairs = stops.Where(s => s.Label != null && s.DispatchAt.HasValue)
            .Select(s => (Label: s.Label!, At: s.DispatchAt!.Value)).Distinct().ToArray();
        var dispatchNames = (await Read("""
            select p.label_id,p.dispatch_at,d.name
            from unnest($1::text[], $2::bigint[]) p(label_id,dispatch_at)
            cross join lateral (
                select name from dispatch_names
                where label_id=p.label_id and effective_from<=p.dispatch_at
                order by effective_from desc limit 1
            ) d
            """, dispatchPairs.Select(p => p.Label).ToArray(),
            r => (Key:(r.GetString(0),r.GetInt64(1)), Name:r.GetString(2)),
            (object)dispatchPairs.Select(p => p.At).ToArray())).ToDictionary(d => d.Key, d => d.Name);
        var labels = (await Read("select id,name from dispatch_labels where id=any($1)",
            stops.Select(s => s.Label).OfType<string>().Distinct().ToArray(),
            r => new Item(r.GetString(0), r.GetString(1)))).ToDictionary(l => l.Id, l => l.Name);
        var editionPairs = stops.Where(s => s.Label != null && editions?.GetValueOrDefault(s.Owner) != null)
            .Select(s => (Edition: editions![s.Owner]!, Label: s.Label!)).Distinct().ToArray();
        var archivedNames = (await Read("""
            select a.edition,a.label_id,a.name from label_editions a
            join unnest($1::text[], $2::text[]) p(e,l) on (a.edition,a.label_id)=(p.e,p.l)
            """, editionPairs.Select(p => p.Edition).ToArray(),
            r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)editionPairs.Select(p => p.Label).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.Select(s =>
        {
            if (s.Label is string dispatchLabel && s.DispatchAt is long dispatchAt &&
                dispatchNames.TryGetValue((dispatchLabel, dispatchAt), out var dispatchName))
                return new VisitRow(s.Id, s.Owner, s.Sequence, dispatchName);

            if (s.Label is string archivedLabel && editions?.GetValueOrDefault(s.Owner) is string edition &&
                archivedNames.TryGetValue((edition, archivedLabel), out var archivedName))
                return new VisitRow(s.Id, s.Owner, s.Sequence, archivedName);

            if (s.Label is string labelId && labels.TryGetValue(labelId, out var label))
                return new VisitRow(s.Id, s.Owner, s.Sequence, label);

            var facilityName = s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                ? alias : names.GetValueOrDefault(s.Facility);
            return new VisitRow(s.Id, s.Owner, s.Sequence, facilityName);
        }).ToArray();
    }

    // Resolve changes whose effective keys depend on filtering, a composite
    // relationship or a union of paths. The caller owns the whole transaction.
    protected async Task<bool> RefreshDerived<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
    {
        object?[] images = [before, after];
        string query;
        object key;
        object[] extra = [];
        object? change = after ?? before;
        switch (change)
        {
            case Stop:
                var owners = images.OfType<Stop>()
                    .Where(s => UseRouteVisibility ? !s.RouteHidden : !s.Cancelled)
                    .Select(s => s.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var page in owners.Chunk(size)) await refresh(page);
                return true;
            case Facility f:
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    $"where s.facility_id=$1 and {VisibleStopPredicate}";
                key = f.Id;
                break;
            case DispatchLabel label:
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    $"where s.dispatch_label_id=$1 and {VisibleStopPredicate}";
                key = label.Id;
                break;
            case LabelEdition:
                var archivePairs = images.OfType<LabelEdition>().Select(a => (a.Edition, a.LabelId))
                    .Distinct().ToArray();
                query = $"""
                    select distinct l.id as root from stops s join loads l on l.id=s.load_id
                    join unnest($1::text[], $4::text[]) p(e,d) on (l.manifest_edition,s.dispatch_label_id)=(p.e,p.d)
                    where {VisibleStopPredicate}
                    """;
                key = archivePairs.Select(a => a.Edition).ToArray();
                extra = [archivePairs.Select(a => a.LabelId).ToArray()];
                break;
            case DispatchName:
                var dispatchStarts = images.OfType<DispatchName>().Select(d => (d.LabelId, d.EffectiveFrom))
                    .Distinct().ToArray();
                query = $"""
                    select distinct l.id as root
                    from unnest($1::text[], $4::bigint[]) p(label_id,effective_from)
                    left join lateral (
                        select effective_from from dispatch_names
                        where label_id=p.label_id and effective_from>p.effective_from
                        order by effective_from limit 1
                    ) next_version on true
                    join stops s on s.dispatch_label_id=p.label_id
                        and s.dispatch_at>=p.effective_from
                        and (next_version.effective_from is null or s.dispatch_at<next_version.effective_from)
                    join loads l on l.id=s.load_id
                    where {VisibleStopPredicate}
                    """;
                key = dispatchStarts.Select(d => d.LabelId).ToArray();
                extra = [dispatchStarts.Select(d => d.EffectiveFrom).ToArray()];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Select(a => (a.CustomerId, a.FacilityId))
                    .Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = $"""
                    select distinct l.id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where {VisibleStopPredicate}
                    """;
                key = pairs.Select(a => a.CustomerId).ToArray();
                extra = [pairs.Select(a => a.FacilityId).ToArray()];
                break;
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct().Chunk(size))
                    await refresh(page);
                return true;
            case EquipmentName:
                var equipmentStarts = images.OfType<EquipmentName>()
                    .Select(n => (n.EquipmentId, n.Market, n.EffectiveFrom)).Distinct().ToArray();
                // When the start is unchanged, only the union of the two validity
                // windows can be affected. Moving, adding or removing a start can
                // also change the winner during the gap after its expiry.
                long? expiryLimit = null;
                if (before is EquipmentName oldName && after is EquipmentName newName &&
                    equipmentStarts.Length == 1 &&
                    oldName.ExpiresAt is long oldExpiry && newName.ExpiresAt is long newExpiry)
                {
                    expiryLimit = Math.Max(oldExpiry, newExpiry);
                }
                query = """
                    select distinct l.id as root
                    from unnest($1::text[], $4::text[], $5::bigint[]) p(equipment_id,market,effective_from)
                    left join lateral (
                        select effective_from from equipment_names
                        where equipment_id=p.equipment_id and market=p.market and effective_from>p.effective_from
                        order by effective_from limit 1
                    ) next_version on true
                    join equipment_assignments a on a.equipment_id=p.equipment_id and a.market=p.market
                        and a.assigned_at>=p.effective_from
                        and (next_version.effective_from is null or a.assigned_at<next_version.effective_from)
                        and (not $6::boolean or a.assigned_at<$7::bigint)
                    join loads l on l.id=a.load_id
                    """;
                key = equipmentStarts.Select(n => n.EquipmentId).ToArray();
                extra = [equipmentStarts.Select(n => n.Market).ToArray(),
                    equipmentStarts.Select(n => n.EffectiveFrom).ToArray(),
                    expiryLimit.HasValue, expiryLimit.GetValueOrDefault()];
                break;
            case UnitName or MarketName or EquipmentPool or EquipmentHold:
                var historyTable = change switch
                {
                    UnitName => "unit_names",
                    MarketName => "market_names",
                    EquipmentPool => "equipment_pools",
                    EquipmentHold => "equipment_holds",
                    _ => throw new ArgumentException("Expected an equipment history record.")
                };
                var partitionColumn = change is MarketName ? "market" : "equipment_id";
                var historyImages = images.OfType<object>().Select(image => image switch
                {
                    UnitName unit => (Partition: unit.EquipmentId, unit.EffectiveFrom, unit.ExpiresAt),
                    MarketName market => (Partition: market.Market, market.EffectiveFrom, market.ExpiresAt),
                    EquipmentPool pool => (Partition: pool.EquipmentId, pool.EffectiveFrom, pool.ExpiresAt),
                    EquipmentHold hold => (Partition: hold.EquipmentId, hold.EffectiveFrom, hold.ExpiresAt),
                    _ => throw new ArgumentException("Expected an equipment history record.")
                }).ToArray();
                var historyStarts = historyImages.Select(n => (n.Partition, n.EffectiveFrom)).Distinct().ToArray();
                long? historyExpiryLimit = null;
                if (historyImages.Length == 2 && historyStarts.Length == 1 &&
                    historyImages[0].ExpiresAt is long firstExpiry && historyImages[1].ExpiresAt is long secondExpiry)
                {
                    historyExpiryLimit = Math.Max(firstExpiry, secondExpiry);
                }
                query = $"""
                    select distinct l.id as root
                    from unnest($1::text[], $4::bigint[]) p(partition_key,effective_from)
                    left join lateral (
                        select effective_from from {historyTable}
                        where {partitionColumn}=p.partition_key and effective_from>p.effective_from
                        order by effective_from limit 1
                    ) next_version on true
                    join equipment_assignments a on a.{partitionColumn}=p.partition_key
                        and a.assigned_at>=p.effective_from
                        and (next_version.effective_from is null or a.assigned_at<next_version.effective_from)
                        and (not $5::boolean or a.assigned_at<$6::bigint)
                    join loads l on l.id=a.load_id
                    """;
                key = historyStarts.Select(n => n.Partition).ToArray();
                extra = [historyStarts.Select(n => n.EffectiveFrom).ToArray(),
                    historyExpiryLimit.HasValue, historyExpiryLimit.GetValueOrDefault()];
                break;
            case Equipment or EquipmentType:
                var units = change is EquipmentType
                    ? "select id from equipment where type_id=$1" : "select $1::text";
                query = $"""
                    with units(id) as ({units})
                    select id as root from loads where equipment_id in (select id from units)
                    union select l.id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units)
                    """;
                key = change is Equipment e ? e.Id : ((EquipmentType)change).Id;
                break;
            case DispatchNote:
                query = "select distinct l.id as root from shipments s join loads l on l.id=s.load_id where s.id=any($1)";
                key = images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray();
                break;
            default:
                return false;
        }
        var cursor = "";
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>$2 order by root limit $3",
                [key, cursor, size, .. extra]);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }
    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName, string? Pool, string? HoldReason);
    protected sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    protected async Task<EquipmentPage> Units(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string> primary)
    {
        if (ids.Count == 0) return new([], []);
        await using var command = Command("""
            select load_id,id,equipment_id,market,assigned_at from equipment_assignments
            where load_id=any($1) limit 101
            """, (object)ids.ToArray());
        List<EquipmentAssignment> assignments = [];
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                if (assignments.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
                assignments.Add(new(rows.GetString(1), rows.GetString(0), rows.GetString(2),
                    rows[3] as string, rows.IsDBNull(4) ? (long?)null : rows.GetInt64(4)));
            }
        }
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        var assignmentTimes = assignments.Where(a => a.Market != null && a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, Market: a.Market!, At: a.AssignedAt!.Value)).Distinct().ToArray();
        var equipmentNames = (await Read("""
            select p.equipment_id,p.market,p.assigned_at,n.name
            from unnest($1::text[], $2::text[], $3::bigint[]) p(equipment_id,market,assigned_at)
            cross join lateral (
                select name,expires_at from equipment_names
                where equipment_id=p.equipment_id and market=p.market and effective_from<=p.assigned_at
                order by effective_from desc limit 1
            ) n
            where n.expires_at is null or p.assigned_at<n.expires_at
            """, assignmentTimes.Select(a => a.EquipmentId).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1), r.GetInt64(2)), Name: r.GetString(3)),
            (object)assignmentTimes.Select(a => a.Market).ToArray(),
            (object)assignmentTimes.Select(a => a.At).ToArray())).ToDictionary(n => n.Key, n => n.Name);
        var unitTimes = assignments.Where(a => a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, At: a.AssignedAt!.Value)).Distinct().ToArray();
        var unitNames = (await Read("""
            select p.equipment_id,p.assigned_at,n.name
            from unnest($1::text[], $2::bigint[]) p(equipment_id,assigned_at)
            cross join lateral (
                select name,expires_at from unit_names
                where equipment_id=p.equipment_id and effective_from<=p.assigned_at
                order by effective_from desc limit 1
            ) n
            where n.expires_at is null or p.assigned_at<n.expires_at
            """, unitTimes.Select(a => a.EquipmentId).ToArray(),
            r => (Key: (r.GetString(0), r.GetInt64(1)), Name: r.GetString(2)),
            (object)unitTimes.Select(a => a.At).ToArray())).ToDictionary(n => n.Key, n => n.Name);
        var pools = (await Read("""
            select p.equipment_id,p.assigned_at,n.name
            from unnest($1::text[], $2::bigint[]) p(equipment_id,assigned_at)
            cross join lateral (
                select name,expires_at from equipment_pools
                where equipment_id=p.equipment_id and effective_from<=p.assigned_at
                order by effective_from desc limit 1
            ) n
            where n.expires_at is null or p.assigned_at<n.expires_at
            """, unitTimes.Select(a => a.EquipmentId).ToArray(),
            r => (Key: (r.GetString(0), r.GetInt64(1)), Name: r.GetString(2)),
            (object)unitTimes.Select(a => a.At).ToArray())).ToDictionary(n => n.Key, n => n.Name);
        var holds = (await Read("""
            select p.equipment_id,p.assigned_at,n.name
            from unnest($1::text[], $2::bigint[]) p(equipment_id,assigned_at)
            cross join lateral (
                select name,expires_at from equipment_holds
                where equipment_id=p.equipment_id and effective_from<=p.assigned_at
                order by effective_from desc limit 1
            ) n
            where n.expires_at is null or p.assigned_at<n.expires_at
            """, unitTimes.Select(a => a.EquipmentId).ToArray(),
            r => (Key: (r.GetString(0), r.GetInt64(1)), Name: r.GetString(2)),
            (object)unitTimes.Select(a => a.At).ToArray())).ToDictionary(n => n.Key, n => n.Name);
        var marketTimes = assignments.Where(a => a.Market != null && a.AssignedAt.HasValue)
            .Select(a => (Market: a.Market!, At: a.AssignedAt!.Value)).Distinct().ToArray();
        var marketNames = (await Read("""
            select p.market,p.assigned_at,n.name
            from unnest($1::text[], $2::bigint[]) p(market,assigned_at)
            cross join lateral (
                select name,expires_at from market_names
                where market=p.market and effective_from<=p.assigned_at
                order by effective_from desc limit 1
            ) n
            where n.expires_at is null or p.assigned_at<n.expires_at
            """, marketTimes.Select(a => a.Market).ToArray(),
            r => (Key: (r.GetString(0), r.GetInt64(1)), Name: r.GetString(2)),
            (object)marketTimes.Select(a => a.At).ToArray())).ToDictionary(n => n.Key, n => n.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        string? AssignmentName(EquipmentAssignment assignment)
        {
            if (assignment.AssignedAt is long assignedAt)
            {
                if (assignment.Market is string market &&
                    equipmentNames.TryGetValue((assignment.EquipmentId, market, assignedAt), out var equipmentName))
                    return equipmentName;
                if (unitNames.TryGetValue((assignment.EquipmentId, assignedAt), out var unitName))
                    return unitName;
                if (assignment.Market is string marketKey &&
                    marketNames.TryGetValue((marketKey, assignedAt), out var marketName))
                    return marketName;
            }
            return Name(assignment.EquipmentId);
        }
        return new(primary.Select(p => new PrimaryUnit(p.Key, Name(p.Value))).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, AssignmentName(a),
                    a.AssignedAt is long assignedAt ? pools.GetValueOrDefault((a.EquipmentId, assignedAt)) : null,
                    a.AssignedAt is long holdAt ? holds.GetValueOrDefault((a.EquipmentId, holdAt)) : null)).ToArray());
    }
}
