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
    private readonly record struct Contribution(string? Pool, string EquipmentId, string? TypeName, bool Held);
    private readonly record struct LoadContribution(Contribution[] Assignments, bool DispatchEligible, string? Carrier);

    private sealed class PoolTotals
    {
        public int Assignments;
        public int Unnamed;
        public int Loads;
        public readonly int[] SharedUnits = new int[3];
        // Unit reference counts track distinct contributing loads.
        public readonly Dictionary<string, int> Units = new(StringComparer.Ordinal);
        public readonly Dictionary<string, int> NamedTypes = new(StringComparer.Ordinal);
    }

    private sealed class DispatchTotals
    {
        public int Assignments;
        public int Loads;
        public int UnnamedAssignments;
        public readonly int[] SharedUnnamedUnits = new int[3];
        public readonly Dictionary<string, int> UnnamedUnits = new(StringComparer.Ordinal);
    }

    private readonly Dictionary<string, LoadContribution> loads = new(StringComparer.Ordinal);
    // The wrapper key allows null and empty pool names to remain distinct.
    private readonly Dictionary<ValueTuple<string?>, PoolTotals> pools = new();
    private readonly Dictionary<(string? Carrier, string? Pool), DispatchTotals> dispatchGroups = new();

    public void Replace(string loadId, Document? current)
    {
        var seenPools = new HashSet<ValueTuple<string?>>();
        var seenUnits = new HashSet<(string? Pool, string EquipmentId)>();
        var seenDispatchPools = new HashSet<ValueTuple<string?>>();
        var seenUnnamedUnits = new HashSet<(string? Pool, string EquipmentId)>();
        if (loads.Remove(loadId, out var previous))
        {
            foreach (var assignment in previous.Assignments)
            {
                var key = ValueTuple.Create(assignment.Pool);
                var totals = pools[key];
                totals.Assignments--;
                bool firstPool = seenPools.Add(key);
                if (firstPool)
                    totals.Loads--;
                if (seenUnits.Add((assignment.Pool, assignment.EquipmentId)))
                {
                    RemoveSharingMember(totals.Units, totals.SharedUnits, assignment.EquipmentId);
                }
                if (assignment.TypeName is string type)
                    RemoveMember(totals.NamedTypes, type);
                else
                    totals.Unnamed--;

                if (previous.DispatchEligible && !assignment.Held)
                    RemoveDispatch(previous.Carrier, assignment, seenDispatchPools.Add(key), seenUnnamedUnits);

                if (totals.Assignments == 0)
                    pools.Remove(key);
            }
        }

        if (current is null || current.AdditionalEquipment.Count == 0)
            return;

        seenPools.Clear();
        seenUnits.Clear();
        seenDispatchPools.Clear();
        seenUnnamedUnits.Clear();
        bool dispatchEligible = current.Stops.Count >= 2;
        var details = current.AdditionalEquipment;
        var contributions = new Contribution[details.Count];
        for (int i = 0; i < details.Count; i++)
        {
            var assignment = details[i];
            contributions[i] = new Contribution(assignment.Pool, assignment.EquipmentId, assignment.TypeName,
                assignment.HoldReason is not null);
            var key = ValueTuple.Create(assignment.Pool);
            if (!pools.TryGetValue(key, out var totals))
            {
                totals = new PoolTotals();
                pools.Add(key, totals);
            }

            totals.Assignments++;
            bool firstPool = seenPools.Add(key);
            if (firstPool)
                totals.Loads++;
            if (seenUnits.Add((assignment.Pool, assignment.EquipmentId)))
            {
                AddSharingMember(totals.Units, totals.SharedUnits, assignment.EquipmentId);
            }
            if (assignment.TypeName is string type)
                AddMember(totals.NamedTypes, type);
            else
                totals.Unnamed++;

            if (dispatchEligible && !contributions[i].Held)
                AddDispatch(current.CarrierName, contributions[i], seenDispatchPools.Add(key), seenUnnamedUnits);
        }
        loads.Add(loadId, new LoadContribution(contributions, dispatchEligible, current.CarrierName));
    }

    private void AddDispatch(string? carrier, Contribution assignment, bool firstPool,
        HashSet<(string? Pool, string EquipmentId)> seenUnnamedUnits)
    {
        var key = (carrier, assignment.Pool);
        if (!dispatchGroups.TryGetValue(key, out var totals))
        {
            totals = new DispatchTotals();
            dispatchGroups.Add(key, totals);
        }

        totals.Assignments++;
        if (firstPool)
            totals.Loads++;
        if (assignment.TypeName is null)
        {
            totals.UnnamedAssignments++;
            if (seenUnnamedUnits.Add((assignment.Pool, assignment.EquipmentId)))
            {
                AddSharingMember(totals.UnnamedUnits, totals.SharedUnnamedUnits, assignment.EquipmentId);
            }
        }
    }

    private void RemoveDispatch(string? carrier, Contribution assignment, bool firstPool,
        HashSet<(string? Pool, string EquipmentId)> seenUnnamedUnits)
    {
        var key = (carrier, assignment.Pool);
        var totals = dispatchGroups[key];
        totals.Assignments--;
        if (firstPool)
            totals.Loads--;
        if (assignment.TypeName is null)
        {
            totals.UnnamedAssignments--;
            if (seenUnnamedUnits.Add((assignment.Pool, assignment.EquipmentId)))
            {
                RemoveSharingMember(totals.UnnamedUnits, totals.SharedUnnamedUnits, assignment.EquipmentId);
            }
        }

        if (totals.Assignments == 0)
            dispatchGroups.Remove(key);
    }

    public IReadOnlyList<PoolSummary> Snapshot()
    {
        var result = new PoolSummary[pools.Count];
        int i = 0;
        foreach (var (key, totals) in pools)
        {
            result[i++] = new PoolSummary(key.Item1, totals.Assignments,
                totals.Units.Count, totals.NamedTypes.Count, totals.Unnamed);
        }
        Array.Sort(result, static (a, b) => ComparePools(a.Pool, b.Pool));
        return result;
    }

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention() => Contention(2);

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention(int minimumLoads)
    {
        int level = SharingLevel(minimumLoads);
        var result = new (string? Pool, int Loads, int SharedUnits)[pools.Count];
        int i = 0;
        foreach (var (key, totals) in pools)
        {
            result[i++] = (key.Item1, totals.Loads, totals.SharedUnits[level]);
        }
        Array.Sort(result, static (a, b) => ComparePools(a.Pool, b.Pool));
        return result;
    }

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch() => Dispatch(2);

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch(int minimumLoads)
    {
        int level = SharingLevel(minimumLoads);
        var result = new (string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)[dispatchGroups.Count];
        int i = 0;
        foreach (var (key, totals) in dispatchGroups)
        {
            result[i++] = (key.Carrier, key.Pool, totals.Loads, totals.UnnamedAssignments, totals.SharedUnnamedUnits[level]);
        }
        Array.Sort(result, static (a, b) =>
        {
            int carrierOrder = ComparePools(a.Carrier, b.Carrier);
            return carrierOrder != 0 ? carrierOrder : ComparePools(a.Pool, b.Pool);
        });
        return result;
    }

    private static int SharingLevel(int minimumLoads)
    {
        if (minimumLoads < 2 || minimumLoads > 4)
            throw new ArgumentOutOfRangeException(nameof(minimumLoads));
        return minimumLoads - 2;
    }

    // Each counter tracks units at or above its threshold (2, 3 or 4 loads).
    // A single distinct-load addition or removal can cross only one threshold.
    private static void AddSharingMember(Dictionary<string, int> members, int[] shared, string key)
    {
        int count = members.GetValueOrDefault(key) + 1;
        members[key] = count;
        if (count >= 2 && count <= 4)
            shared[count - 2]++;
    }

    private static void RemoveSharingMember(Dictionary<string, int> members, int[] shared, string key)
    {
        int count = members[key];
        if (count >= 2 && count <= 4)
            shared[count - 2]--;
        if (count == 1)
            members.Remove(key);
        else
            members[key] = count - 1;
    }

    private static int ComparePools(string? a, string? b)
    {
        if (a is null) return b is null ? 0 : 1;
        if (b is null) return -1;
        return StringComparer.Ordinal.Compare(a, b);
    }

    private static void AddMember(Dictionary<string, int> members, string key)
    {
        members[key] = members.GetValueOrDefault(key) + 1;
    }

    private static void RemoveMember(Dictionary<string, int> members, string key)
    {
        int count = members[key];
        if (count == 1)
            members.Remove(key);
        else
            members[key] = count - 1;
    }
}

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size, useRouteVisibility: false)
    {
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        (after ?? before) is DispatchLabel or LabelEdition or DispatchName
            ? Task.CompletedTask
            : ApplyToPublishedAsync(scope => RefreshChange(scope, before, after));

    async Task RefreshChange<T>(Guid scope, T? before, T? after) where T : class
    {
        if (await RefreshRouteChange(scope, before, after) ||
            await RefreshDerived(before, after, ids => Replace(scope, ids)))
            return;

        switch (after ?? before)
        {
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
        Shipment s => s.LoadId,
        TrackingEvent e => e.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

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
        var shipmentRows = await Read(
            "select load_id,id,name from shipments where load_id=any($1) order by id",
            owners, r => new Shipment(r.GetString(1), r.GetString(0), r.GetString(2)));
        var shipments = shipmentRows.ToLookup(s => s.LoadId, s => new Item(s.Id, s.Name));
        var events = (await Read("select load_id,id,name from tracking_events where load_id=any($1) order by id",
            owners, r => (Owner: r.GetString(0), Value: new Item(r.GetString(1), r.GetString(2)))))
            .ToLookup(e => e.Owner, e => e.Value);
        var shipmentOwners = shipmentRows.ToDictionary(s => s.Id, s => s.LoadId);
        var notes = (await Read("select id,shipment_id,name from dispatch_notes where shipment_id=any($1) order by id",
            shipmentOwners.Keys.ToArray(), r => (Owner: shipmentOwners[r.GetString(1)],
                Value: new Item(r.GetString(0), r.GetString(2)))))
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
        : base(sql, db, name, size, useRouteVisibility: true)
    {
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if ((after ?? before) is Load or Customer or Stop or Facility or FacilityAlias or DispatchLabel or LabelEdition or DispatchName)
            return ApplyToPublishedAsync(scope => RefreshRouteChange(scope, before, after));

        return Task.CompletedTask;
    }

    protected override async Task Replace(Guid scope, string[] ids)
    {
        var loads = new List<(string Id, string Reference, string? CustomerId, string? ManifestEdition)>();
        await using var command = Command("""
            select id,reference,customer_id,manifest_edition from loads where id=any($1)
            """, (object)ids);
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string));
        }

        var customers = (await Read("select id,name from customers where id=any($1)",
            loads.Select(l => l.CustomerId).OfType<string>().Distinct().ToArray(),
            r => (Id: r.GetString(0), Name: r.GetString(1)))).ToDictionary(c => c.Id, c => c.Name);
        var owners = loads.Select(l => l.Id).ToArray();
        var visits = await ReadVisits(owners, loads.ToDictionary(l => l.Id,
            l => l.CustomerId is string id && customers.ContainsKey(id) ? id : null),
            loads.ToDictionary(l => l.Id, l => l.ManifestEdition));
        await Save(scope, ids, loads.Select(l => new RouteDocument(l.Id, l.Reference,
            l.CustomerId is string id ? customers.GetValueOrDefault(id) : null,
            visits[l.Id].ToArray())));
    }
}

public abstract class Store<TResult>(NpgsqlConnection connection, IMongoDatabase database, string name, int pageSize,
    bool useRouteVisibility) : Inputs(connection, database, pageSize, useRouteVisibility) where TResult : class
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
            select d.body from builds b
            left join documents d on d.scope=b.id and d.root=$2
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
            await Command("update builds set last_root=$2 where id=$1", scope, cursor).ExecuteNonQueryAsync();
            await page.CommitAsync();
        }
        await using var publish = await sql.BeginTransactionAsync();
        await Command("delete from builds where name=$1 and last_root is null", name).ExecuteNonQueryAsync();
        await Command("update builds set last_root=null where id=$1", scope).ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    protected abstract Task Replace(Guid scope, string[] ids);

    protected async Task ApplyToPublishedAsync(Func<Guid, Task> refresh)
    {
        await using var change = await sql.BeginTransactionAsync();
        await refresh(await Published());
        await change.CommitAsync();
    }

    protected async Task<bool> RefreshRouteChange<T>(Guid scope, T? before, T? after) where T : class
    {
        switch (after ?? before)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                return true;
            case Customer customer:
                await RefreshOwners(scope, customer.Id,
                    "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                return true;
            case Stop or Facility or FacilityAlias or DispatchLabel or LabelEdition or DispatchName:
                return await RefreshDerived(before, after, ids => Replace(scope, ids));
            default:
                return false;
        }
    }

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

    protected async Task<ILookup<string, Visit>> ReadVisits(string[] owners, IReadOnlyDictionary<string, string?> customers,
        IReadOnlyDictionary<string, string?>? editions = null)
    {
        return (await Visits(owners, customers, editions)).ToLookup(s => s.LoadId, s => new Visit(s.Id, s.Sequence, s.FacilityName));
    }

    protected async Task Save(Guid scope, string[] ids, IEnumerable<TResult> documents)
    {
        await Command("delete from documents where scope=$1 and root=any($2)", scope, ids).ExecuteNonQueryAsync();
        await Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents)).ExecuteNonQueryAsync();
    }
}

public abstract class Inputs(NpgsqlConnection connection, IMongoDatabase database, int pageSize, bool useRouteVisibility)
{
    protected readonly NpgsqlConnection sql = connection;
    protected readonly IMongoDatabase db = database;
    protected readonly int size = pageSize;

    protected NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
        {
            if (value is long?[])
                command.Parameters.Add(new NpgsqlParameter
                {
                    NpgsqlDbType = NpgsqlTypes.NpgsqlDbType.Array | NpgsqlTypes.NpgsqlDbType.Bigint,
                    Value = value
                });
            else
                command.Parameters.AddWithValue(value);
        }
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

    string VisibleStops => useRouteVisibility ? " and not s.route_hidden" : " and not s.cancelled";

    bool IsVisible(Stop stop) => useRouteVisibility ? !stop.RouteHidden : !stop.Cancelled;

    protected sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

    protected async Task<VisitRow[]> Visits(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string?> customers,
        IReadOnlyDictionary<string, string?>? editions)
    {
        var labelColumn = useRouteVisibility ? ",s.dispatch_label_id,s.dispatch_at" : "";
        var stops = await Read($"""
            select s.id,s.load_id,s.sequence,s.facility_id{labelColumn}
            from stops s
            where s.load_id=any($1)
            """ + VisibleStops + " order by s.sequence,s.id", ids,
            r => (Id:r.GetString(0), Owner:r.GetString(1), Sequence:r.GetInt32(2),
                  Facility:r.GetString(3), Customer:customers[r.GetString(1)],
                  LabelId:useRouteVisibility ? r[4] as string : null,
                  DispatchAt:useRouteVisibility && !r.IsDBNull(5) ? r.GetInt64(5) : (long?)null,
                  Edition:editions?.GetValueOrDefault(r.GetString(1))));
        var dispatchKeys = stops.Where(s => s.LabelId != null && s.DispatchAt.HasValue)
            .Select(s => (LabelId:s.LabelId!, DispatchAt:s.DispatchAt!.Value)).Distinct().ToArray();
        Dictionary<(string, long), string> effectiveNames = useRouteVisibility
            ? (await Read("""
                select p.label_id,p.dispatch_at,winner.name
                from unnest($1::text[], $2::bigint[]) p(label_id,dispatch_at)
                join lateral (
                    select d.name from dispatch_names d
                    where d.label_id=p.label_id and d.effective_from<=p.dispatch_at
                    order by d.effective_from desc limit 1
                ) winner on true
                """, dispatchKeys.Select(k => k.LabelId).ToArray(),
                r => (Key:(r.GetString(0),r.GetInt64(1)), Name:r.GetString(2)),
                (object)dispatchKeys.Select(k => k.DispatchAt).ToArray())).ToDictionary(a => a.Key, a => a.Name)
            : [];
        var editionPairs = stops.Where(s => s.Edition != null && s.LabelId != null)
            .Select(s => (Edition:s.Edition!, LabelId:s.LabelId!)).Distinct().ToArray();
        Dictionary<(string, string), string> archivedNames = useRouteVisibility
            ? (await Read("""
                select a.edition,a.label_id,a.name from label_editions a
                join unnest($1::text[], $2::text[]) p(e,l) on (a.edition,a.label_id)=(p.e,p.l)
                """, editionPairs.Select(p => p.Edition).ToArray(),
                r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
                (object)editionPairs.Select(p => p.LabelId).ToArray())).ToDictionary(a => a.Key, a => a.Name)
            : [];
        Dictionary<string, string> labels = useRouteVisibility
            ? (await Read("select id,name from dispatch_labels where id=any($1)",
                stops.Select(s => s.LabelId).OfType<string>().Distinct().ToArray(),
                r => new DispatchLabel(r.GetString(0), r.GetString(1)))).ToDictionary(l => l.Id, l => l.Name)
            : [];
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.Select(s => new VisitRow(s.Id, s.Owner, s.Sequence,
            VisitName(s.DispatchAt, s.Edition, s.LabelId, s.Customer, s.Facility,
                effectiveNames, archivedNames, labels, names, aliases))).ToArray();
    }

    static string? VisitName(long? dispatchAt, string? edition, string? labelId, string? customerId, string facilityId,
        IReadOnlyDictionary<(string, long), string> effectiveNames,
        IReadOnlyDictionary<(string, string), string> archivedNames,
        IReadOnlyDictionary<string, string> labels, IReadOnlyDictionary<string, string> facilities,
        IReadOnlyDictionary<(string, string), string> aliases)
    {
        if (labelId is not null && dispatchAt is long time && effectiveNames.TryGetValue((labelId, time), out var effective))
            return effective;
        if (edition is not null && labelId is not null && archivedNames.TryGetValue((edition, labelId), out var archived))
            return archived;
        if (labelId is not null && labels.TryGetValue(labelId, out var label))
            return label;
        if (!facilities.TryGetValue(facilityId, out var facility))
            return null;
        return customerId is not null && aliases.TryGetValue((customerId, facilityId), out var alias)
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
                    .Where(IsVisible)
                    .Select(s => s.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var page in owners.Chunk(size)) await refresh(page);
                return true;
            case Facility f:
                query = "select distinct s.load_id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$1" + VisibleStops;
                args = [f.Id];
                break;
            case DispatchLabel label when useRouteVisibility:
                query = """
                    select distinct s.load_id as root from stops s join loads l on l.id=s.load_id
                    where s.dispatch_label_id=$1
                    """ + VisibleStops;
                args = [label.Id];
                break;
            case LabelEdition when useRouteVisibility:
                var editionPairs = images.OfType<LabelEdition>()
                    .Select(a => (a.Edition, a.LabelId)).Distinct().ToArray();
                query = """
                    select distinct l.id as root from loads l join stops s on s.load_id=l.id
                    join unnest($1::text[], $4::text[]) p(e,d) on (l.manifest_edition,s.dispatch_label_id)=(p.e,p.d)
                    where true
                    """ + VisibleStops;
                args = [editionPairs.Select(a => a.Edition).ToArray(), editionPairs.Select(a => a.LabelId).ToArray()];
                break;
            case DispatchName when useRouteVisibility:
                var intervals = images.OfType<DispatchName>()
                    .Select(d => (d.LabelId, d.EffectiveFrom)).Distinct().ToArray();
                query = """
                    select distinct s.load_id as root
                    from unnest($1::text[], $4::bigint[]) p(label_id,effective_from)
                    left join lateral (
                        select d.effective_from from dispatch_names d
                        where d.label_id=p.label_id and d.effective_from>p.effective_from
                        order by d.effective_from limit 1
                    ) next_version on true
                    join stops s on s.dispatch_label_id=p.label_id
                        and s.dispatch_at>=p.effective_from
                        and (next_version.effective_from is null or s.dispatch_at<next_version.effective_from)
                    join loads l on l.id=s.load_id
                    where true
                    """ + VisibleStops;
                args = [intervals.Select(d => d.LabelId).ToArray(), intervals.Select(d => d.EffectiveFrom).ToArray()];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>()
                    .Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct s.load_id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + VisibleStops;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct().Chunk(size))
                    await refresh(page);
                return true;
            case EquipmentName when !useRouteVisibility:
                (query, args) = EquipmentNameOwners(images.OfType<EquipmentName>());
                break;
            case UnitName when !useRouteVisibility:
                (query, args) = SingleKeyNameOwners("unit_names", "equipment_id",
                    images.OfType<UnitName>().Select(n => (n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)));
                break;
            case MarketName when !useRouteVisibility:
                (query, args) = SingleKeyNameOwners("market_names", "market",
                    images.OfType<MarketName>().Select(n => (n.Market, n.EffectiveFrom, n.ExpiresAt)));
                break;
            case EquipmentPool when !useRouteVisibility:
                (query, args) = SingleKeyNameOwners("equipment_pools", "equipment_id",
                    images.OfType<EquipmentPool>().Select(n => (n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)));
                break;
            case EquipmentHold when !useRouteVisibility:
                (query, args) = SingleKeyNameOwners("equipment_holds", "equipment_id",
                    images.OfType<EquipmentHold>().Select(n => (n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)));
                break;
            case Equipment or EquipmentType:
                var units = change is EquipmentType
                    ? "select id from equipment where type_id=$1" : "select $1::text";
                query = $"""
                    with units(id) as ({units})
                    select id as root from loads where equipment_id in (select id from units)
                    union select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units)
                    """;
                args = [change is Equipment e ? e.Id : ((EquipmentType)change).Id];
                break;
            case DispatchNote:
                query = "select distinct s.load_id as root from shipments s join loads l on l.id=s.load_id where s.id=any($1)";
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

    protected static (string Query, object[] Args) EquipmentNameOwners(IEnumerable<EquipmentName> images)
    {
        var versions = images.ToArray();
        var sameStart = versions.Length == 2 &&
            (versions[0].EquipmentId, versions[0].Market, versions[0].EffectiveFrom) ==
            (versions[1].EquipmentId, versions[1].Market, versions[1].EffectiveFrom);
        // A changed start can alter the winning predecessor even after its expiry.
        var intervals = versions.Select(n => (n.EquipmentId, n.Market, n.EffectiveFrom,
            ExpiresAt: sameStart ? n.ExpiresAt : null)).Distinct().ToArray();
        return ("""
            select distinct l.id as root
            from unnest($1::text[], $4::text[], $5::bigint[], $6::bigint[])
                p(equipment_id,market,effective_from,expires_at)
            left join lateral (
                select n.effective_from from equipment_names n
                where n.equipment_id=p.equipment_id and n.market=p.market
                    and n.effective_from>p.effective_from
                order by n.effective_from limit 1
            ) next_version on true
            join equipment_assignments a on a.equipment_id=p.equipment_id and a.market=p.market
                and a.assigned_at>=p.effective_from
                and (next_version.effective_from is null or a.assigned_at<next_version.effective_from)
                and (p.expires_at is null or a.assigned_at<p.expires_at)
            join loads l on l.id=a.load_id
            """, [intervals.Select(n => n.EquipmentId).ToArray(),
                intervals.Select(n => n.Market).ToArray(), intervals.Select(n => n.EffectiveFrom).ToArray(),
                intervals.Select(n => n.ExpiresAt).ToArray()]);
    }

    static (string Query, object[] Args) SingleKeyNameOwners(string table, string column,
        IEnumerable<(string Key, long EffectiveFrom, long? ExpiresAt)> images)
    {
        var versions = images.ToArray();
        var sameStart = versions.Length == 2 &&
            (versions[0].Key, versions[0].EffectiveFrom) == (versions[1].Key, versions[1].EffectiveFrom);
        var intervals = versions.Select(n => (n.Key, n.EffectiveFrom,
            ExpiresAt: sameStart ? n.ExpiresAt : null)).Distinct().ToArray();
        return ($"""
            select distinct l.id as root
            from unnest($1::text[], $4::bigint[], $5::bigint[])
                p(partition_key,effective_from,expires_at)
            left join lateral (
                select n.effective_from from {table} n
                where n.{column}=p.partition_key and n.effective_from>p.effective_from
                order by n.effective_from limit 1
            ) next_version on true
            join equipment_assignments a on a.{column}=p.partition_key
                and a.assigned_at>=p.effective_from
                and (next_version.effective_from is null or a.assigned_at<next_version.effective_from)
                and (p.expires_at is null or a.assigned_at<p.expires_at)
            join loads l on l.id=a.load_id
            """, [intervals.Select(n => n.Key).ToArray(),
                intervals.Select(n => n.EffectiveFrom).ToArray(), intervals.Select(n => n.ExpiresAt).ToArray()]);
    }

    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName,
        string? Pool, string? HoldReason);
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
                    rows[3] as string, rows.IsDBNull(4) ? null : rows.GetInt64(4)));
            }
        }
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        var assignmentKeys = AssignmentNameKeys(assignments);
        var effectiveNames = (await Read("""
            select p.equipment_id,p.market,p.assigned_at,winner.name,winner.expires_at
            from unnest($1::text[], $2::text[], $3::bigint[]) p(equipment_id,market,assigned_at)
            join lateral (
                select n.name,n.expires_at from equipment_names n
                where n.equipment_id=p.equipment_id and n.market=p.market
                    and n.effective_from<=p.assigned_at
                order by n.effective_from desc limit 1
            ) winner on true
            """, assignmentKeys.Select(k => k.EquipmentId).ToArray(),
            r => (Key:(r.GetString(0),r.GetString(1),r.GetInt64(2)),
                Winner:(Name:r.GetString(3), ExpiresAt:r.IsDBNull(4) ? (long?)null : r.GetInt64(4))),
            (object)assignmentKeys.Select(k => k.Market).ToArray(),
            (object)assignmentKeys.Select(k => k.AssignedAt).ToArray())).ToDictionary(e => e.Key, e => e.Winner);
        var unitNames = await SingleKeyNames("unit_names", "equipment_id", assignments
            .Where(a => a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, a.AssignedAt!.Value)));
        var marketNames = await SingleKeyNames("market_names", "market", assignments
            .Where(a => a.Market != null && a.AssignedAt.HasValue)
            .Select(a => (a.Market!, a.AssignedAt!.Value)));
        var pools = await SingleKeyNames("equipment_pools", "equipment_id", assignments
            .Where(a => a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, a.AssignedAt!.Value)));
        var holds = await SingleKeyNames("equipment_holds", "equipment_id", assignments
            .Where(a => a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, a.AssignedAt!.Value)));
        return ProjectEquipment(primary, assignments, units, types, effectiveNames, unitNames, marketNames, pools, holds);
    }

    async Task<Dictionary<(string, long), (string Name, long? ExpiresAt)>> SingleKeyNames(string table, string column,
        IEnumerable<(string Key, long AssignedAt)> requests)
    {
        var keys = requests.Distinct().ToArray();
        var winners = await Read($"""
            select p.partition_key,p.assigned_at,winner.name,winner.expires_at
            from unnest($1::text[], $2::bigint[]) p(partition_key,assigned_at)
            join lateral (
                select n.name,n.expires_at from {table} n
                where n.{column}=p.partition_key and n.effective_from<=p.assigned_at
                order by n.effective_from desc limit 1
            ) winner on true
            """, keys.Select(k => k.Key).ToArray(),
            r => (Key:(r.GetString(0),r.GetInt64(1)), Name:r.GetString(2),
                ExpiresAt:r.IsDBNull(3) ? (long?)null : r.GetInt64(3)),
            (object)keys.Select(k => k.AssignedAt).ToArray());
        return winners.ToDictionary(w => w.Key, w => (w.Name, w.ExpiresAt));
    }

    protected static (string EquipmentId, string Market, long AssignedAt)[] AssignmentNameKeys(
        IEnumerable<EquipmentAssignment> assignments) =>
        assignments.Where(a => a.Market != null && a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, Market:a.Market!, AssignedAt:a.AssignedAt!.Value)).Distinct().ToArray();

    protected static EquipmentPage ProjectEquipment(IReadOnlyDictionary<string, string> primary,
        IEnumerable<EquipmentAssignment> assignments, IReadOnlyDictionary<string, Equipment> units,
        IReadOnlyDictionary<string, string> types,
        IReadOnlyDictionary<(string, string, long), (string Name, long? ExpiresAt)> effectiveNames,
        IReadOnlyDictionary<(string, long), (string Name, long? ExpiresAt)> unitNames,
        IReadOnlyDictionary<(string, long), (string Name, long? ExpiresAt)> marketNames,
        IReadOnlyDictionary<(string, long), (string Name, long? ExpiresAt)> pools,
        IReadOnlyDictionary<(string, long), (string Name, long? ExpiresAt)> holds)
    {
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        string? AssignmentName(EquipmentAssignment assignment)
        {
            if (assignment.AssignedAt is long time)
            {
                if (assignment.Market is string market &&
                    effectiveNames.TryGetValue((assignment.EquipmentId, market, time), out var winner) &&
                    (winner.ExpiresAt is null || time < winner.ExpiresAt))
                    return winner.Name;
                if (unitNames.TryGetValue((assignment.EquipmentId, time), out var unitName) &&
                    (unitName.ExpiresAt is null || time < unitName.ExpiresAt))
                    return unitName.Name;
                if (assignment.Market is string marketKey &&
                    marketNames.TryGetValue((marketKey, time), out var marketName) &&
                    (marketName.ExpiresAt is null || time < marketName.ExpiresAt))
                    return marketName.Name;
            }
            return Name(assignment.EquipmentId);
        }
        string? AssignmentHistory(EquipmentAssignment assignment,
            IReadOnlyDictionary<(string, long), (string Name, long? ExpiresAt)> history)
        {
            if (assignment.AssignedAt is long time &&
                history.TryGetValue((assignment.EquipmentId, time), out var winner) &&
                (winner.ExpiresAt is null || time < winner.ExpiresAt))
                return winner.Name;
            return null;
        }
        return new(primary.Select(p => new PrimaryUnit(p.Key, Name(p.Value))).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, AssignmentName(a),
                    AssignmentHistory(a, pools), AssignmentHistory(a, holds))).ToArray());
    }
}
