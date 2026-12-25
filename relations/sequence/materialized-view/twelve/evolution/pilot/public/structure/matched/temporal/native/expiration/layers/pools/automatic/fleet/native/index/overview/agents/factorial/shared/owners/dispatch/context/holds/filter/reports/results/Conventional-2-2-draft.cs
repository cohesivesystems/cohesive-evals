using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed partial record Document
{
    public IReadOnlyList<PoolSummary> EquipmentPools => AdditionalEquipment
        .GroupBy(a => a.Pool, StringComparer.Ordinal)
        .OrderBy(g => g.Key is null)
        .ThenBy(g => g.Key, StringComparer.Ordinal)
        .Select(g => new PoolSummary(g.Key, g.Count(),
            g.Select(a => a.EquipmentId).Distinct(StringComparer.Ordinal).Count(),
            g.Select(a => a.TypeName).OfType<string>().Distinct(StringComparer.Ordinal).Count(),
            g.Count(a => a.TypeName is null)))
        .ToArray();
}

public sealed class FleetPools
{
    private readonly record struct PoolKey(string? Name);
    private readonly record struct DispatchKey(string? Carrier, string? Pool);
    private readonly record struct Contribution(PoolKey Pool, string EquipmentId, string? TypeName,
        DispatchKey? DispatchGroup);

    private sealed class UnitOwners
    {
        private readonly Dictionary<string, int> owners = new(StringComparer.Ordinal);
        private readonly Dictionary<(string LoadId, string EquipmentId), int> unitAssignments = new();
        private readonly int[] sharedUnits = new int[3];

        public int Count => owners.Count;
        public int SharedUnits(int minimumLoads) => sharedUnits[minimumLoads - 2];

        public void Add(string loadId, string equipmentId)
        {
            var key = (loadId, equipmentId);
            int count = unitAssignments.GetValueOrDefault(key);
            unitAssignments[key] = count + 1;
            // Only the first assignment of a unit on a load adds an owner.
            if (count == 0)
            {
                Increment(owners, equipmentId);
                int ownerCount = owners[equipmentId];
                // A unit enters a new severity level only when it reaches that threshold.
                if (ownerCount >= 2 && ownerCount <= 4)
                    sharedUnits[ownerCount - 2]++;
            }
        }

        public void Remove(string loadId, string equipmentId)
        {
            var key = (loadId, equipmentId);
            int count = unitAssignments[key];
            if (count == 1)
            {
                unitAssignments.Remove(key);
                int ownerCount = owners[equipmentId];
                // Removing the last assignment on a load can cross one threshold down.
                if (ownerCount >= 2 && ownerCount <= 4)
                    sharedUnits[ownerCount - 2]--;
                Decrement(owners, equipmentId);
            }
            else
                unitAssignments[key] = count - 1;
        }
    }

    private sealed class PoolTotals
    {
        public int Assignments;
        public int Unnamed;
        public readonly UnitOwners Units = new();
        public readonly Dictionary<string, int> NamedTypes = new(StringComparer.Ordinal);
        public readonly Dictionary<string, int> Loads = new(StringComparer.Ordinal);

        public void Add(string loadId, Contribution contribution)
        {
            Assignments++;
            Increment(Loads, loadId);
            Units.Add(loadId, contribution.EquipmentId);
            if (contribution.TypeName is string type)
                Increment(NamedTypes, type);
            else
                Unnamed++;
        }

        public void Remove(string loadId, Contribution contribution)
        {
            Assignments--;
            Decrement(Loads, loadId);
            Units.Remove(loadId, contribution.EquipmentId);
            if (contribution.TypeName is string type)
                Decrement(NamedTypes, type);
            else
                Unnamed--;
        }
    }

    private sealed class DispatchTotals
    {
        public readonly Dictionary<string, int> Loads = new(StringComparer.Ordinal);
        public readonly UnitOwners UnnamedUnits = new();
        public int UnnamedAssignments;

        public void Add(string loadId, Contribution contribution)
        {
            Increment(Loads, loadId);
            if (contribution.TypeName is null)
            {
                UnnamedAssignments++;
                UnnamedUnits.Add(loadId, contribution.EquipmentId);
            }
        }

        public void Remove(string loadId, Contribution contribution)
        {
            Decrement(Loads, loadId);
            if (contribution.TypeName is null)
            {
                UnnamedAssignments--;
                UnnamedUnits.Remove(loadId, contribution.EquipmentId);
            }
        }
    }

    private static void Increment(Dictionary<string, int> counts, string key)
    {
        counts[key] = counts.GetValueOrDefault(key) + 1;
    }

    private static void Decrement(Dictionary<string, int> counts, string key)
    {
        int count = counts[key];
        if (count == 1)
            counts.Remove(key);
        else
            counts[key] = count - 1;
    }

    private readonly Dictionary<string, Contribution[]> loads = new(StringComparer.Ordinal);
    private readonly Dictionary<PoolKey, PoolTotals> pools = new();
    private readonly Dictionary<DispatchKey, DispatchTotals> dispatchGroups = new();

    public void Replace(string loadId, Document? current)
    {
        // Copy only the fields needed for future removal, since the caller can reuse
        // its assignment buffer as soon as this method returns.
        var details = current?.AdditionalEquipment;
        bool dispatchEligible = current != null && current.Stops.Count >= 2;
        var next = new Contribution[details?.Count ?? 0];
        for (int i = 0; i < next.Length; i++)
        {
            var assignment = details![i];
            DispatchKey? dispatchGroup = dispatchEligible && assignment.HoldReason is null
                ? new DispatchKey(current!.CarrierName, assignment.Pool) : null;
            next[i] = new Contribution(new PoolKey(assignment.Pool), assignment.EquipmentId, assignment.TypeName,
                dispatchGroup);
        }

        if (loads.Remove(loadId, out var previous))
        {
            foreach (var contribution in previous)
            {
                var totals = pools[contribution.Pool];
                totals.Remove(loadId, contribution);
                if (totals.Assignments == 0)
                    pools.Remove(contribution.Pool);
                if (contribution.DispatchGroup is DispatchKey group)
                {
                    var dispatch = dispatchGroups[group];
                    dispatch.Remove(loadId, contribution);
                    if (dispatch.Loads.Count == 0)
                        dispatchGroups.Remove(group);
                }
            }
        }

        if (next.Length == 0) return;

        foreach (var contribution in next)
        {
            if (!pools.TryGetValue(contribution.Pool, out var totals))
            {
                totals = new PoolTotals();
                pools.Add(contribution.Pool, totals);
            }
            totals.Add(loadId, contribution);
            if (contribution.DispatchGroup is DispatchKey group)
            {
                if (!dispatchGroups.TryGetValue(group, out var dispatch))
                {
                    dispatch = new DispatchTotals();
                    dispatchGroups.Add(group, dispatch);
                }
                dispatch.Add(loadId, contribution);
            }
        }
        loads.Add(loadId, next);
    }

    public IReadOnlyList<PoolSummary> Snapshot() => pools
        .OrderBy(p => p.Key.Name is null)
        .ThenBy(p => p.Key.Name, StringComparer.Ordinal)
        .Select(p => new PoolSummary(p.Key.Name, p.Value.Assignments,
            p.Value.Units.Count, p.Value.NamedTypes.Count, p.Value.Unnamed))
        .ToArray();

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention() => Contention(2);

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention(int minimumLoads)
    {
        if (minimumLoads < 2 || minimumLoads > 4)
            throw new ArgumentOutOfRangeException(nameof(minimumLoads));

        return pools
            .OrderBy(p => p.Key.Name is null)
            .ThenBy(p => p.Key.Name, StringComparer.Ordinal)
            .Select(p => (Pool: p.Key.Name, Loads: p.Value.Loads.Count,
                SharedUnits: p.Value.Units.SharedUnits(minimumLoads)))
            .ToArray();
    }

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch() => Dispatch(2);

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch(int minimumLoads)
    {
        if (minimumLoads < 2 || minimumLoads > 4)
            throw new ArgumentOutOfRangeException(nameof(minimumLoads));

        return dispatchGroups
            .OrderBy(p => p.Key.Carrier is null)
            .ThenBy(p => p.Key.Carrier, StringComparer.Ordinal)
            .ThenBy(p => p.Key.Pool is null)
            .ThenBy(p => p.Key.Pool, StringComparer.Ordinal)
            .Select(p => (Carrier: p.Key.Carrier, Pool: p.Key.Pool, Loads: p.Value.Loads.Count,
                UnnamedAssignments: p.Value.UnnamedAssignments,
                SharedUnnamedUnits: p.Value.UnnamedUnits.SharedUnits(minimumLoads)))
            .ToArray();
    }
}

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    public override Task ApplyAsync<T>(T? before, T? after) where T : class =>
        (after ?? before) is DispatchLabel or LabelEdition or DispatchName ? Task.CompletedTask : base.ApplyAsync(before, after);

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
        var extra = units.Extra.ToLookup(e => e.LoadId,
            e => new AssignedUnit(e.Id, e.EquipmentId, e.TypeName, e.Pool, e.HoldReason));
        var visits = await ReadVisits(owners, loads.ToDictionary(l => l.Id, l => l.CustomerId));
        Task<(string Owner, Item Value)[]> Items(string table) =>
            Read($"""select load_id,id,name from {table} where load_id=any($1) order by id collate "C" """,
                owners, r => (r.GetString(0), new Item(r.GetString(1), r.GetString(2))));
        var shipmentRows = await Items("shipments");
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Value.Id, s => s.Owner);
        var shipments = shipmentRows.ToLookup(s => s.Owner, s => s.Value);
        var events = (await Items("tracking_events")).ToLookup(e => e.Owner, e => e.Value);
        var notes = (await Read("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1) order by id collate "C"
            """, shipmentOwners.Keys.ToArray(),
            r => (Owner: shipmentOwners[r.GetString(0)], Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(n => n.Owner, n => n.Value);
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
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override bool UsesRouteVisibility => true;

    public override Task ApplyAsync<T>(T? before, T? after) where T : class =>
        (after ?? before) is Load or Customer or Stop or Facility or FacilityAlias or DispatchLabel or LabelEdition or DispatchName
            ? base.ApplyAsync(before, after)
            : Task.CompletedTask;

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId, string? Edition)>();
        await using var command = Command(
            "select id,reference,customer_id,manifest_edition from loads where id=any($1)", (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string));
        }

        var customers = (await Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(c => c.Id, c => c.Name);
        var matchedCustomers = loads.ToDictionary(l => l.Id,
            l => l.CustomerId is string id && customers.ContainsKey(id) ? id : null);
        var visits = await ReadVisits(loads.Select(l => l.Id).ToArray(), matchedCustomers,
            loads.ToDictionary(l => l.Id, l => l.Edition));

        await Save(scope, ids, loads.Select(l => new RouteDocument(l.Id, l.Reference,
            matchedCustomers[l.Id] is string id ? customers[id] : null, visits[l.Id].ToArray())));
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
            scope uuid references builds on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """).ExecuteNonQueryAsync();

    async Task<Guid> Published() =>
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

    public virtual async Task ApplyAsync<T>(T? before, T? after) where T : class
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

    protected abstract Task Replace(Guid scope, string[] ids);

    protected async Task<ILookup<string, Visit>> ReadVisits(string[] owners, IReadOnlyDictionary<string, string?> customers,
        IReadOnlyDictionary<string, string?>? editions = null)
    {
        return (await Visits(owners, customers, editions)).ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, s.FacilityName));
    }

    protected async Task Save<T>(Guid scope, string[] ids, IEnumerable<T> documents)
    {
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}

// Each related source is capped before document assembly.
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

    protected virtual async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    protected virtual async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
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

    protected virtual async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

    protected virtual bool UsesRouteVisibility => false;

    string VisibleStopFilter => UsesRouteVisibility ? " and not s.route_hidden" : " and not s.cancelled";

    bool IsVisibleStop(Stop stop) => UsesRouteVisibility ? !stop.RouteHidden : !stop.Cancelled;

    protected sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

    protected async Task<VisitRow[]> Visits(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string?> customers,
        IReadOnlyDictionary<string, string?>? editions = null)
    {
        var labelColumn = UsesRouteVisibility ? ",s.dispatch_label_id,s.dispatch_at" : "";
        var stops = await Read($"""
            select s.id,s.load_id,s.sequence,s.facility_id{labelColumn}
            from stops s
            where s.load_id=any($1)
            """ + VisibleStopFilter + """ order by s.sequence,s.id collate "C" """, ids,
            r => (Id:r.GetString(0), Owner:r.GetString(1), Sequence:r.GetInt32(2),
                  Facility:r.GetString(3), Customer:customers[r.GetString(1)],
                  Label:UsesRouteVisibility ? r[4] as string : null,
                  DispatchAt:UsesRouteVisibility && !r.IsDBNull(5) ? r.GetInt64(5) : (long?)null));
        var dispatchNames = (await Read("""
            select s.id,winner.name from stops s
            cross join lateral (
                select n.name from dispatch_names n
                where n.label_id=s.dispatch_label_id and n.effective_from<=s.dispatch_at
                order by n.effective_from desc limit 1
            ) winner
            where s.id=any($1)
            """, stops.Where(s => s.Label != null && s.DispatchAt.HasValue).Select(s => s.Id).ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(n => n.Id, n => n.Name);
        var labels = (await Read("select id,name from dispatch_labels where id=any($1)",
            stops.Select(s => s.Label).OfType<string>().Distinct().ToArray(),
            r => new DispatchLabel(r.GetString(0), r.GetString(1)))).ToDictionary(l => l.Id, l => l.Name);
        var editionPairs = stops.Select(s => (Edition: editions?.GetValueOrDefault(s.Owner), s.Label))
            .Where(p => p.Edition != null && p.Label != null)
            .Select(p => (Edition: p.Edition!, Label: p.Label!)).Distinct().ToArray();
        var archivedNames = (await Read("""
            select a.edition,a.label_id,a.name from label_editions a
            join unnest($1::text[], $2::text[]) p(e,l) on (a.edition,a.label_id)=(p.e,p.l)
            """, editionPairs.Select(p => p.Edition).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
            (object)editionPairs.Select(p => p.Label).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.Select(s => new VisitRow(s.Id, s.Owner, s.Sequence,
            VisitName(s.Label, s.Customer, s.Facility, labels, aliases, names,
                editions?.GetValueOrDefault(s.Owner), archivedNames, dispatchNames.GetValueOrDefault(s.Id)))).ToArray();
    }

    internal static string? VisitName(string? labelId, string? customerId, string facilityId,
        IReadOnlyDictionary<string, string> labels, IReadOnlyDictionary<(string, string), string> aliases,
        IReadOnlyDictionary<string, string> facilities, string? edition = null,
        IReadOnlyDictionary<(string, string), string>? archivedNames = null, string? dispatchName = null)
    {
        if (dispatchName != null)
            return dispatchName;
        if (edition != null && labelId != null && archivedNames != null &&
            archivedNames.TryGetValue((edition, labelId), out var archivedName))
            return archivedName;
        if (labelId != null && labels.TryGetValue(labelId, out var label))
            return label;
        if (!facilities.TryGetValue(facilityId, out var facility))
            return null;
        return customerId != null && aliases.TryGetValue((customerId, facilityId), out var alias)
            ? alias : facility;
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
                    .Where(IsVisibleStop)
                    .Select(s => s.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var page in owners.Chunk(size)) await refresh(page);
                return true;
            case Facility f:
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$1" + VisibleStopFilter;
                args = [f.Id];
                break;
            case DispatchLabel label:
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.dispatch_label_id=$1" + VisibleStopFilter;
                args = [label.Id];
                break;
            case LabelEdition:
                var archivePairs = images.OfType<LabelEdition>()
                    .Select(a => (a.Edition, a.LabelId)).Distinct().ToArray();
                query = """
                    select distinct l.id as root from loads l join stops s on s.load_id=l.id
                    join unnest($1::text[], $4::text[]) p(e,k) on (l.manifest_edition,s.dispatch_label_id)=(p.e,p.k)
                    where true
                    """ + VisibleStopFilter;
                args = [archivePairs.Select(a => a.Edition).ToArray(), archivePairs.Select(a => a.LabelId).ToArray()];
                break;
            case DispatchName:
                var versions = images.OfType<DispatchName>()
                    .Select(n => (n.LabelId, n.EffectiveFrom)).Distinct().ToArray();
                query = """
                    select distinct l.id as root
                    from unnest($1::text[], $4::bigint[]) p(label_id, start_at)
                    left join lateral (
                        select n.effective_from from dispatch_names n
                        where n.label_id=p.label_id and n.effective_from>p.start_at
                        order by n.effective_from limit 1
                    ) boundary on true
                    join stops s on s.dispatch_label_id=p.label_id and s.dispatch_at>=p.start_at
                        and (boundary.effective_from is null or s.dispatch_at<boundary.effective_from)
                    join loads l on l.id=s.load_id
                    where true
                    """ + VisibleStopFilter;
                args = [versions.Select(n => n.LabelId).ToArray(), versions.Select(n => n.EffectiveFrom).ToArray()];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct l.id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + VisibleStopFilter;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct().Chunk(size))
                    await refresh(page);
                return true;
            case EquipmentName:
                var equipmentVersions = images.OfType<EquipmentName>()
                    .Select(n => (n.EquipmentId, n.Market, n.EffectiveFrom)).Distinct().ToArray();
                query = """
                    select distinct l.id as root
                    from unnest($1::text[], $4::text[], $5::bigint[]) p(equipment_id, market, start_at)
                    left join lateral (
                        select n.effective_from from equipment_names n
                        where n.equipment_id=p.equipment_id and n.market=p.market
                            and n.effective_from>p.start_at
                        order by n.effective_from limit 1
                    ) boundary on true
                    join equipment_assignments a on a.equipment_id=p.equipment_id and a.market=p.market
                        and a.assigned_at>=p.start_at
                        and (boundary.effective_from is null or a.assigned_at<boundary.effective_from)
                    join loads l on l.id=a.load_id
                    """;
                args = [equipmentVersions.Select(n => n.EquipmentId).ToArray(),
                    equipmentVersions.Select(n => n.Market).ToArray(),
                    equipmentVersions.Select(n => n.EffectiveFrom).ToArray()];
                // A correction at the same start affects only the union of the two
                // validity windows, still capped by the current successor above.
                // Inserts, deletes and moves can also change the winner in expired gaps.
                if (before is EquipmentName oldOffer && after is EquipmentName newOffer &&
                    oldOffer.EquipmentId == newOffer.EquipmentId && oldOffer.Market == newOffer.Market &&
                    oldOffer.EffectiveFrom == newOffer.EffectiveFrom &&
                    oldOffer.ExpiresAt is long oldEnd && newOffer.ExpiresAt is long newEnd)
                {
                    query += " where a.assigned_at<$6";
                    args = [.. args, Math.Max(oldEnd, newEnd)];
                }
                break;
            case UnitName:
                var unitVersions = images.OfType<UnitName>()
                    .Select(n => (Key: n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)).ToArray();
                (query, args) = SinglePartitionHistoryOwners("unit_names", "equipment_id", unitVersions);
                break;
            case MarketName:
                var marketVersions = images.OfType<MarketName>()
                    .Select(n => (Key: n.Market, n.EffectiveFrom, n.ExpiresAt)).ToArray();
                (query, args) = SinglePartitionHistoryOwners("market_names", "market", marketVersions);
                break;
            case EquipmentPool:
                var poolVersions = images.OfType<EquipmentPool>()
                    .Select(n => (Key: n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)).ToArray();
                (query, args) = SinglePartitionHistoryOwners("equipment_pools", "equipment_id", poolVersions);
                break;
            case EquipmentHold:
                var holdVersions = images.OfType<EquipmentHold>()
                    .Select(n => (Key: n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)).ToArray();
                (query, args) = SinglePartitionHistoryOwners("equipment_holds", "equipment_id", holdVersions);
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
                args = [change is Equipment e ? e.Id : ((EquipmentType)change).Id];
                break;
            case DispatchNote:
                query = "select distinct l.id as root from shipments s join loads l on l.id=s.load_id where s.id=any($1)";
                args = [images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray()];
                break;
            default:
                return false;
        }
        var cursor = "";
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>$2 order by root limit $3",
                [args[0], cursor, size, .. args.Skip(1)]);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }

    static (string Query, object[] Args) SinglePartitionHistoryOwners(string table, string column,
        (string Key, long EffectiveFrom, long? ExpiresAt)[] versions)
    {
        var starts = versions.Select(n => (n.Key, n.EffectiveFrom)).Distinct().ToArray();
        var query = $"""
            select distinct l.id as root
            from unnest($1::text[], $4::bigint[]) p(partition_key, start_at)
            left join lateral (
                select n.effective_from from {table} n
                where n.{column}=p.partition_key and n.effective_from>p.start_at
                order by n.effective_from limit 1
            ) boundary on true
            join equipment_assignments a on a.{column}=p.partition_key
                and a.assigned_at>=p.start_at
                and (boundary.effective_from is null or a.assigned_at<boundary.effective_from)
            join loads l on l.id=a.load_id
            """;
        object[] args = [starts.Select(n => n.Key).ToArray(), starts.Select(n => n.EffectiveFrom).ToArray()];
        // Same-start corrections use the union of the old and new validity windows.
        // A changed start or partition can affect expired gaps as well.
        if (versions.Length == 2 && starts.Length == 1 &&
            versions[0].ExpiresAt is long oldEnd && versions[1].ExpiresAt is long newEnd)
        {
            query += " where a.assigned_at<$5";
            args = [.. args, Math.Max(oldEnd, newEnd)];
        }
        return (query, args);
    }

    async Task<Dictionary<(string, long), string>> SinglePartitionHistoryNames(string table, string column,
        IEnumerable<(string Key, long AssignedAt)> requested)
    {
        var keys = requested.Distinct().ToArray();
        return (await Read($"""
            select p.partition_key,p.assigned_at,winner.name
            from unnest($1::text[], $2::bigint[]) p(partition_key, assigned_at)
            cross join lateral (
                select n.name,n.expires_at from {table} n
                where n.{column}=p.partition_key and n.effective_from<=p.assigned_at
                order by n.effective_from desc limit 1
            ) winner
            where winner.expires_at is null or p.assigned_at<winner.expires_at
            """, keys.Select(k => k.Key).ToArray(),
            r => (Key: (r.GetString(0), r.GetInt64(1)), Name: r.GetString(2)),
            keys.Select(k => k.AssignedAt).ToArray())).ToDictionary(n => n.Key, n => n.Name);
    }

    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName,
        string? Pool, string? HoldReason);
    protected sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    protected async Task<EquipmentPage> Units(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string> primary)
    {
        if (ids.Count == 0) return new([], []);
        var assignments = await Read("""
            select load_id,id,equipment_id,market,assigned_at from equipment_assignments
            where load_id=any($1)
            """, ids, r => new EquipmentAssignment(r.GetString(1), r.GetString(0), r.GetString(2),
                r[3] as string, r.IsDBNull(4) ? null : r.GetInt64(4)));
        var historyKeys = assignments.Where(a => a.Market != null && a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, Market: a.Market!, AssignedAt: a.AssignedAt!.Value))
            .Distinct().ToArray();
        var historicalNames = (await Read("""
            select p.equipment_id,p.market,p.assigned_at,winner.name
            from unnest($1::text[], $2::text[], $3::bigint[]) p(equipment_id, market, assigned_at)
            cross join lateral (
                select n.name,n.expires_at from equipment_names n
                where n.equipment_id=p.equipment_id and n.market=p.market
                    and n.effective_from<=p.assigned_at
                order by n.effective_from desc limit 1
            ) winner
            where winner.expires_at is null or p.assigned_at<winner.expires_at
            """, historyKeys.Select(k => k.EquipmentId).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1), r.GetInt64(2)), Name: r.GetString(3)),
            historyKeys.Select(k => k.Market).ToArray(), historyKeys.Select(k => k.AssignedAt).ToArray()))
            .ToDictionary(n => n.Key, n => n.Name);
        var unitNames = await SinglePartitionHistoryNames("unit_names", "equipment_id",
            assignments.Where(a => a.AssignedAt.HasValue)
                .Select(a => (a.EquipmentId, a.AssignedAt!.Value)));
        var marketNames = await SinglePartitionHistoryNames("market_names", "market",
            assignments.Where(a => a.Market != null && a.AssignedAt.HasValue)
                .Select(a => (a.Market!, a.AssignedAt!.Value)));
        var pools = await SinglePartitionHistoryNames("equipment_pools", "equipment_id",
            assignments.Where(a => a.AssignedAt.HasValue)
                .Select(a => (a.EquipmentId, a.AssignedAt!.Value)));
        var holds = await SinglePartitionHistoryNames("equipment_holds", "equipment_id",
            assignments.Where(a => a.AssignedAt.HasValue)
                .Select(a => (a.EquipmentId, a.AssignedAt!.Value)));
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        string? AssignmentName(EquipmentAssignment assignment)
        {
            if (assignment.AssignedAt is long assignedAt)
            {
                if (assignment.Market is string market &&
                    historicalNames.TryGetValue((assignment.EquipmentId, market, assignedAt), out var historicalName))
                    return historicalName;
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
                    a.AssignedAt is long holdAt ? holds.GetValueOrDefault((a.EquipmentId, holdAt)) : null))
                .ToArray());
    }
}
