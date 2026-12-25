using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed partial record Document
{
    public IReadOnlyList<PoolSummary> EquipmentPools => AdditionalEquipment
        .GroupBy(unit => unit.Pool, StringComparer.Ordinal)
        .OrderBy(group => group.Key is null)
        .ThenBy(group => group.Key, StringComparer.Ordinal)
        .Select(group => new PoolSummary(
            group.Key,
            group.Count(),
            group.Select(unit => unit.EquipmentId).Distinct(StringComparer.Ordinal).Count(),
            group.Select(unit => unit.TypeName).OfType<string>().Distinct(StringComparer.Ordinal).Count(),
            group.Count(unit => unit.TypeName is null)))
        .ToArray();
}

public sealed class FleetPools
{
    private readonly record struct Contribution(string? Pool, string EquipmentId, string? TypeName, bool Held);
    private readonly record struct LoadContributions(Contribution[] Units, string? Carrier, bool DispatchEligible);

    private sealed class PoolCounts
    {
        public int Assignments;
        public int Unnamed;
        public readonly int[] SharedUnits = new int[3];
        public readonly Dictionary<string, int> Loads = new(StringComparer.Ordinal);
        // Units counts distinct loads per equipment ID. Memberships counts
        // assignments within each load and unit pair.
        public readonly Dictionary<string, int> Units = new(StringComparer.Ordinal);
        private readonly Dictionary<(string LoadId, string EquipmentId), int> memberships = new();
        public readonly Dictionary<string, int> NamedTypes = new(StringComparer.Ordinal);

        public void Add(string loadId, Contribution contribution)
        {
            Assignments++;
            Increment(Loads, loadId);
            var membership = (loadId, contribution.EquipmentId);
            int assignments = memberships.GetValueOrDefault(membership) + 1;
            memberships[membership] = assignments;
            if (assignments == 1)
            {
                Increment(Units, contribution.EquipmentId);
                UpdateSharing(SharedUnits, Units[contribution.EquipmentId], 1);
            }
            if (contribution.TypeName is string name)
                Increment(NamedTypes, name);
            else
                Unnamed++;
        }

        public void Remove(string loadId, Contribution contribution)
        {
            Assignments--;
            Decrement(Loads, loadId);
            var membership = (loadId, contribution.EquipmentId);
            int assignments = memberships[membership] - 1;
            if (assignments == 0)
            {
                memberships.Remove(membership);
                UpdateSharing(SharedUnits, Units[contribution.EquipmentId], -1);
                Decrement(Units, contribution.EquipmentId);
            }
            else
                memberships[membership] = assignments;
            if (contribution.TypeName is string name)
                Decrement(NamedTypes, name);
            else
                Unnamed--;
        }

    }

    private static void Increment(Dictionary<string, int> counts, string key)
    {
        counts[key] = counts.GetValueOrDefault(key) + 1;
    }

    // A distinct load joining or leaving a unit crosses at most one threshold.
    // Pass the membership count after joining or before leaving.
    private static void UpdateSharing(int[] totals, int loadCount, int change)
    {
        if (loadCount >= 2 && loadCount <= 4)
            totals[loadCount - 2] += change;
    }

    private static void Decrement(Dictionary<string, int> counts, string key)
    {
        int remaining = counts[key] - 1;
        if (remaining == 0)
            counts.Remove(key);
        else
            counts[key] = remaining;
    }

    private sealed class DispatchCounts
    {
        public int UnnamedAssignments;
        public readonly int[] SharedUnnamedUnits = new int[3];
        public readonly Dictionary<string, int> Loads = new(StringComparer.Ordinal);
        private readonly Dictionary<string, int> unnamedUnits = new(StringComparer.Ordinal);
        private readonly Dictionary<(string LoadId, string EquipmentId), int> unnamedMemberships = new();

        public void Add(string loadId, Contribution contribution)
        {
            Increment(Loads, loadId);
            if (contribution.TypeName is not null)
                return;

            UnnamedAssignments++;
            var membership = (loadId, contribution.EquipmentId);
            int assignments = unnamedMemberships.GetValueOrDefault(membership) + 1;
            unnamedMemberships[membership] = assignments;
            if (assignments == 1)
            {
                Increment(unnamedUnits, contribution.EquipmentId);
                UpdateSharing(SharedUnnamedUnits, unnamedUnits[contribution.EquipmentId], 1);
            }
        }

        public void Remove(string loadId, Contribution contribution)
        {
            Decrement(Loads, loadId);
            if (contribution.TypeName is not null)
                return;

            UnnamedAssignments--;
            var membership = (loadId, contribution.EquipmentId);
            int assignments = unnamedMemberships[membership] - 1;
            if (assignments == 0)
            {
                unnamedMemberships.Remove(membership);
                UpdateSharing(SharedUnnamedUnits, unnamedUnits[contribution.EquipmentId], -1);
                Decrement(unnamedUnits, contribution.EquipmentId);
            }
            else
                unnamedMemberships[membership] = assignments;
        }
    }

    private readonly Dictionary<string, LoadContributions> loads = new(StringComparer.Ordinal);
    // A tuple key allows null and empty pool names to remain distinct.
    private readonly Dictionary<ValueTuple<string?>, PoolCounts> pools = new();
    private readonly Dictionary<(string? Carrier, string? Pool), DispatchCounts> dispatch = new();

    public void Replace(string loadId, Document? current)
    {
        if (loads.Remove(loadId, out var previous))
        {
            foreach (var contribution in previous.Units)
            {
                var key = ValueTuple.Create(contribution.Pool);
                var counts = pools[key];
                counts.Remove(loadId, contribution);
                if (counts.Assignments == 0)
                    pools.Remove(key);

                if (previous.DispatchEligible && !contribution.Held)
                {
                    var dispatchKey = (previous.Carrier, contribution.Pool);
                    var dispatchCounts = dispatch[dispatchKey];
                    dispatchCounts.Remove(loadId, contribution);
                    if (dispatchCounts.Loads.Count == 0)
                        dispatch.Remove(dispatchKey);
                }
            }
        }

        if (current is null || current.AdditionalEquipment.Count == 0)
            return;

        // Copy only the values needed for future removal. The caller owns the detail buffer.
        var contributions = new Contribution[current.AdditionalEquipment.Count];
        bool dispatchEligible = current.Stops.Count >= 2;
        for (int i = 0; i < contributions.Length; i++)
        {
            var unit = current.AdditionalEquipment[i];
            var contribution = new Contribution(unit.Pool, unit.EquipmentId, unit.TypeName, unit.HoldReason is not null);
            contributions[i] = contribution;
            var key = ValueTuple.Create(contribution.Pool);
            if (!pools.TryGetValue(key, out var counts))
            {
                counts = new PoolCounts();
                pools.Add(key, counts);
            }
            counts.Add(loadId, contribution);

            if (dispatchEligible && !contribution.Held)
            {
                var dispatchKey = (current.CarrierName, contribution.Pool);
                if (!dispatch.TryGetValue(dispatchKey, out var dispatchCounts))
                {
                    dispatchCounts = new DispatchCounts();
                    dispatch.Add(dispatchKey, dispatchCounts);
                }
                dispatchCounts.Add(loadId, contribution);
            }
        }
        loads.Add(loadId, new LoadContributions(contributions, current.CarrierName, dispatchEligible));
    }

    public IReadOnlyList<PoolSummary> Snapshot() => pools
        .OrderBy(pair => pair.Key.Item1 is null)
        .ThenBy(pair => pair.Key.Item1, StringComparer.Ordinal)
        .Select(pair => new PoolSummary(pair.Key.Item1, pair.Value.Assignments,
            pair.Value.Units.Count, pair.Value.NamedTypes.Count, pair.Value.Unnamed))
        .ToArray();

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention() => Contention(2);

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention(int minimumLoads)
    {
        ValidateMinimumLoads(minimumLoads);
        return pools
            .OrderBy(pair => pair.Key.Item1 is null)
            .ThenBy(pair => pair.Key.Item1, StringComparer.Ordinal)
            .Select(pair => (Pool: pair.Key.Item1, Loads: pair.Value.Loads.Count,
                SharedUnits: pair.Value.SharedUnits[minimumLoads - 2]))
            .ToArray();
    }

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch() => Dispatch(2);

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch(int minimumLoads)
    {
        ValidateMinimumLoads(minimumLoads);
        return dispatch
            .OrderBy(pair => pair.Key.Carrier is null)
            .ThenBy(pair => pair.Key.Carrier, StringComparer.Ordinal)
            .ThenBy(pair => pair.Key.Pool is null)
            .ThenBy(pair => pair.Key.Pool, StringComparer.Ordinal)
            .Select(pair => (pair.Key.Carrier, pair.Key.Pool, Loads: pair.Value.Loads.Count,
                pair.Value.UnnamedAssignments, SharedUnnamedUnits: pair.Value.SharedUnnamedUnits[minimumLoads - 2]))
            .ToArray();
    }

    private static void ValidateMinimumLoads(int minimumLoads)
    {
        if (minimumLoads < 2 || minimumLoads > 4)
            throw new ArgumentOutOfRangeException(nameof(minimumLoads));
    }
}

public sealed class Search : Store<Document>, ISearch
{
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override bool Handles(object change) => change is not (DispatchLabel or LabelEdition or DispatchName);

    protected override async Task ApplyOtherAsync(Guid scope, object? before, object? after, object change)
    {
        object?[] images = [before, after];
        switch (change)
        {
            case Shipment or TrackingEvent:
                var ids = images.OfType<object>().Select(Owner).Distinct();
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
                await RefreshOwners(scope, c.Id,
                    "select id from loads where carrier_id=$1 and id>$2 order by id limit $3");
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
    }

    static string Owner(object row) => row switch
    {
        Shipment shipment => shipment.LoadId,
        TrackingEvent trackingEvent => trackingEvent.LoadId,
        _ => throw new ArgumentException("Expected a child record.")
    };

    protected override async Task<IEnumerable<Document>> ReadDocuments(string[] ids)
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
            Read($"select load_id,id,name from {table} where load_id=any($1) order by id",
                owners, r => (r.GetString(0), new Item(r.GetString(1), r.GetString(2))));
        var shipmentRows = await Items("shipments");
        var shipments = shipmentRows.ToLookup(row => row.Owner, row => row.Value);
        var shipmentOwners = shipmentRows.ToDictionary(row => row.Value.Id, row => row.Owner);
        var events = (await Items("tracking_events")).ToLookup(row => row.Owner, row => row.Value);
        var notes = (await Read("""
            select shipment_id,id,name from dispatch_notes where shipment_id=any($1) order by id
            """, shipmentOwners.Keys.ToArray(),
            row => (Owner: shipmentOwners[row.GetString(0)], Value: new Item(row.GetString(1), row.GetString(2)))))
            .ToLookup(row => row.Owner, row => row.Value);
        var preferences = await Names("preferences", loads.Select(l => l.CustomerId));
        var profiles = await Names("profiles", loads.Select(l => l.CarrierId));
        return loads.Select(l => new Document(l.Id, l.Reference, l.Carrier, l.Customer,
            primary.GetValueOrDefault(l.Id),
            l.CustomerId == null ? null : preferences.GetValueOrDefault(l.CustomerId),
            l.CarrierId == null ? null : profiles.GetValueOrDefault(l.CarrierId),
            visits[l.Id].ToArray(), shipments[l.Id].ToArray(), events[l.Id].ToArray(), notes[l.Id].ToArray(), l.External
            , managers.TryGetValue(l.Id, out var managerId) ? managerNames.GetValueOrDefault(managerId) : null
            , extra[l.Id].ToArray()
        ));
    }
}

public sealed class RouteSearch : Store<RouteDocument>
{
    public RouteSearch(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
        : base(sql, db, name, size)
    {
    }

    protected override bool UsesRouteVisibility => true;

    protected override bool Handles(object change) => change is DispatchLabel or LabelEdition or DispatchName || base.Handles(change);

    protected override async Task<IEnumerable<RouteDocument>> ReadDocuments(string[] ids)
    {
        var roots = await ReadLoadRoutes(ids);
        var customers = (await Read("select id,name from customers where id=any($1)",
            roots.Select(root => root.CustomerId).OfType<string>().Distinct().ToArray(),
            row => new Customer(row.GetString(0), row.GetString(1)))).ToDictionary(customer => customer.Id);
        var matchedCustomers = roots.ToDictionary(root => root.Id,
            root => root.CustomerId is string id ? customers.GetValueOrDefault(id) : null);
        var visits = await ReadVisits(roots.Select(root => root.Id).ToArray(),
            matchedCustomers.ToDictionary(pair => pair.Key, pair => pair.Value?.Id),
            roots.ToDictionary(root => root.Id, root => root.ManifestEdition));
        return roots.Select(root => new RouteDocument(root.Id, root.Reference,
            matchedCustomers[root.Id]?.Name, visits[root.Id].ToArray()));
    }

    async Task<(string Id, string Reference, string? CustomerId, string? ManifestEdition)[]> ReadLoadRoutes(string[] ids)
    {
        await using var command = Command("select id,reference,customer_id,manifest_edition from loads where id=any($1)", (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        var roots = new List<(string Id, string Reference, string? CustomerId, string? ManifestEdition)>();
        while (await rows.ReadAsync())
            roots.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string));
        return roots.ToArray();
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
            select d.body from builds b
            left join documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return await command.ExecuteScalarAsync() switch
        {
            string json => JsonSerializer.Deserialize<TResult>(json),
            DBNull => null,
            _ => throw new InvalidOperationException("No published view.")
        };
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
        await using var promote = Command("update builds set last_root=null where id=$1", scope);
        await promote.ExecuteNonQueryAsync();
        await publish.CommitAsync();
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        var change = after ?? before;
        if (change is null || !Handles(change))
            return;

        await using var transaction = await sql.BeginTransactionAsync();
        var scope = await Published();
        switch (change)
        {
            case Load load:
                await Replace(scope, [load.Id]);
                break;
            case Customer customer:
                await RefreshOwners(scope, customer.Id,
                    "select id from loads where customer_id=$1 and id>$2 order by id limit $3");
                break;
            default:
                if (!await RefreshDerived(before, after, ids => Replace(scope, ids)))
                    await ApplyOtherAsync(scope, before, after, change);
                break;
        }
        await transaction.CommitAsync();
    }

    protected virtual bool Handles(object change) =>
        change is Load or Customer or Stop or Facility or FacilityAlias;

    protected virtual Task ApplyOtherAsync(Guid scope, object? before, object? after, object change) =>
        throw new ArgumentException("Unsupported change.", nameof(change));

    protected abstract Task<IEnumerable<TResult>> ReadDocuments(string[] ids);

    protected async Task Replace(Guid scope, string[] ids)
    {
        var documents = await ReadDocuments(ids);
        await using var delete = Command("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await delete.ExecuteNonQueryAsync();
        await using var insert = Command("""
            INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
        await insert.ExecuteNonQueryAsync();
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

    protected virtual bool UsesRouteVisibility => false;

    string VisibleStops => UsesRouteVisibility ? " and not s.route_hidden" : " and not s.cancelled";

    bool IsVisible(Stop stop) => UsesRouteVisibility ? !stop.RouteHidden : !stop.Cancelled;

    protected sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

    protected async Task<VisitRow[]> Visits(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string?> customers,
        IReadOnlyDictionary<string, string?>? editions)
    {
        var labelColumn = UsesRouteVisibility ? ",s.dispatch_label_id,s.dispatch_at" : "";
        var stops = await Read($"""
            select s.id,s.load_id,s.sequence,s.facility_id{labelColumn}
            from stops s
            where s.load_id=any($1)
            """ + VisibleStops + " order by s.sequence,s.id", ids,
            r => (Id:r.GetString(0), Owner:r.GetString(1), Sequence:r.GetInt32(2),
                  Facility:r.GetString(3), Customer:customers[r.GetString(1)],
                  Label:UsesRouteVisibility ? r[4] as string : null,
                  DispatchAt:UsesRouteVisibility && !r.IsDBNull(5) ? (long?)r.GetInt64(5) : null));
        Dictionary<string, string> labels = [];
        Dictionary<(string Edition, string Label), string> archivedNames = [];
        Dictionary<(string Label, long DispatchAt), string> effectiveNames = [];
        if (UsesRouteVisibility)
        {
            labels = (await Read("select id,name from dispatch_labels where id=any($1)",
                stops.Select(s => s.Label).OfType<string>().Distinct().ToArray(),
                r => new DispatchLabel(r.GetString(0), r.GetString(1)))).ToDictionary(l => l.Id, l => l.Name);
            var editionPairs = stops.Select(s => (Edition: editions![s.Owner], s.Label))
                .Where(pair => pair.Edition != null && pair.Label != null)
                .Select(pair => (Edition: pair.Edition!, Label: pair.Label!)).Distinct().ToArray();
            archivedNames = (await Read("""
                select e.edition,e.label_id,e.name from label_editions e
                join unnest($1::text[], $2::text[]) p(edition,label_id)
                    on (e.edition,e.label_id)=(p.edition,p.label_id)
                """, editionPairs.Select(p => p.Edition).ToArray(),
                r => (Key: (r.GetString(0), r.GetString(1)), Name: r.GetString(2)),
                (object)editionPairs.Select(p => p.Label).ToArray())).ToDictionary(e => e.Key, e => e.Name);
            var dispatchPairs = stops.Where(s => s.Label != null && s.DispatchAt.HasValue)
                .Select(s => (Label: s.Label!, DispatchAt: s.DispatchAt!.Value)).Distinct().ToArray();
            effectiveNames = (await Read("""
                select p.label_id,p.dispatch_at,n.name
                from unnest($1::text[], $2::bigint[]) p(label_id,dispatch_at)
                join lateral (
                    select name from dispatch_names
                    where label_id=p.label_id and effective_from<=p.dispatch_at
                    order by effective_from desc limit 1
                ) n on true
                """, dispatchPairs.Select(p => p.Label).ToArray(),
                r => (Key: (r.GetString(0), r.GetInt64(1)), Name: r.GetString(2)),
                dispatchPairs.Select(p => p.DispatchAt).ToArray())).ToDictionary(n => n.Key, n => n.Name);
        }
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
            if (s.Label is string effectiveLabelId && s.DispatchAt is long dispatchAt &&
                effectiveNames.TryGetValue((effectiveLabelId, dispatchAt), out var effectiveName))
                return new VisitRow(s.Id, s.Owner, s.Sequence, effectiveName);

            if (s.Label is string archivedLabelId && editions![s.Owner] is string edition &&
                archivedNames.TryGetValue((edition, archivedLabelId), out var archivedName))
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
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$1" + VisibleStops;
                args = [f.Id];
                break;
            case DispatchLabel label:
                query = "select distinct l.id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.dispatch_label_id=$1" + VisibleStops;
                args = [label.Id];
                break;
            case LabelEdition:
                var editionPairs = images.OfType<LabelEdition>()
                    .Select(e => (e.Edition, e.LabelId)).Distinct().ToArray();
                query = """
                    select distinct l.id as root from loads l join stops s on s.load_id=l.id
                    join unnest($1::text[], $4::text[]) p(edition,label_id)
                        on (l.manifest_edition,s.dispatch_label_id)=(p.edition,p.label_id)
                    where true
                    """ + VisibleStops;
                args = [editionPairs.Select(p => p.Edition).ToArray(), editionPairs.Select(p => p.LabelId).ToArray()];
                break;
            case DispatchName:
                var dispatchStarts = images.OfType<DispatchName>()
                    .Select(n => (n.LabelId, n.EffectiveFrom)).Distinct().ToArray();
                query = """
                    select distinct l.id as root
                    from unnest($1::text[], $4::bigint[]) p(label_id,effective_from)
                    left join lateral (
                        select effective_from from dispatch_names
                        where label_id=p.label_id and effective_from>p.effective_from
                        order by effective_from limit 1
                    ) later on true
                    join stops s on s.dispatch_label_id=p.label_id
                        and s.dispatch_at>=p.effective_from
                        and (later.effective_from is null or s.dispatch_at<later.effective_from)
                    join loads l on l.id=s.load_id
                    where true
                    """ + VisibleStops;
                args = [dispatchStarts.Select(p => p.LabelId).ToArray(),
                    dispatchStarts.Select(p => p.EffectiveFrom).ToArray()];
                break;
            case FacilityAlias:
                var aliasPairs = images.OfType<FacilityAlias>().Select(a => (a.CustomerId, a.FacilityId)).Distinct().ToArray();
                var existing = await Names("facilities", aliasPairs.Select(pair => pair.FacilityId));
                var pairs = aliasPairs.Where(pair => existing.ContainsKey(pair.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct l.id as root from stops s join loads l on l.id=s.load_id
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
            case EquipmentName:
                var equipmentStarts = images.OfType<EquipmentName>()
                    .Select(n => (n.EquipmentId, n.Market, n.EffectiveFrom)).Distinct().ToArray();
                // Only an edit at the same start can restrict fan-out to the
                // union of the validity windows. Moving or removing a start
                // can also change the winning predecessor in an expired gap.
                long? validityEnd = null;
                if (equipmentStarts.Length == 1 &&
                    before is EquipmentName { ExpiresAt: long oldEnd } &&
                    after is EquipmentName { ExpiresAt: long newEnd })
                    validityEnd = Math.Max(oldEnd, newEnd);
                query = """
                    select distinct l.id as root
                    from unnest($1::text[], $4::text[], $5::bigint[]) p(equipment_id,market,effective_from)
                    left join lateral (
                        select effective_from from equipment_names
                        where equipment_id=p.equipment_id and market=p.market
                            and effective_from>p.effective_from
                        order by effective_from limit 1
                    ) later on true
                    join equipment_assignments a on a.equipment_id=p.equipment_id and a.market=p.market
                        and a.assigned_at>=p.effective_from
                        and (later.effective_from is null or a.assigned_at<later.effective_from)
                        and (not $6 or a.assigned_at<$7)
                    join loads l on l.id=a.load_id
                    """;
                args = [equipmentStarts.Select(p => p.EquipmentId).ToArray(),
                    equipmentStarts.Select(p => p.Market).ToArray(),
                    equipmentStarts.Select(p => p.EffectiveFrom).ToArray(),
                    validityEnd.HasValue, validityEnd.GetValueOrDefault()];
                break;
            case UnitName:
                (query, args) = HistoryOwners("unit_names", "equipment_id",
                    images.OfType<UnitName>().Select(n => (n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)).ToArray());
                break;
            case MarketName:
                (query, args) = HistoryOwners("market_names", "market",
                    images.OfType<MarketName>().Select(n => (n.Market, n.EffectiveFrom, n.ExpiresAt)).ToArray());
                break;
            case EquipmentPool:
                (query, args) = HistoryOwners("equipment_pools", "equipment_id",
                    images.OfType<EquipmentPool>().Select(n => (n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)).ToArray());
                break;
            case EquipmentHold:
                (query, args) = HistoryOwners("equipment_holds", "equipment_id",
                    images.OfType<EquipmentHold>().Select(n => (n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)).ToArray());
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

    static (string Query, object[] Args) HistoryOwners(string table, string keyColumn,
        (string Key, long Start, long? End)[] images)
    {
        var starts = images.Select(n => (n.Key, n.Start)).Distinct().ToArray();
        // A correction at the same start only affects the union of its two
        // validity windows. Inserting, deleting or moving a start also affects gaps.
        long? validityEnd = null;
        if (images.Length == 2 && starts.Length == 1 &&
            images[0].End is long oldEnd && images[1].End is long newEnd)
            validityEnd = Math.Max(oldEnd, newEnd);

        var query = $"""
            select distinct l.id as root
            from unnest($1::text[], $4::bigint[]) p(history_key,effective_from)
            left join lateral (
                select effective_from from {table}
                where {keyColumn}=p.history_key and effective_from>p.effective_from
                order by effective_from limit 1
            ) later on true
            join equipment_assignments a on a.{keyColumn}=p.history_key
                and a.assigned_at>=p.effective_from
                and (later.effective_from is null or a.assigned_at<later.effective_from)
                and (not $5 or a.assigned_at<$6)
            join loads l on l.id=a.load_id
            """;
        return (query, [starts.Select(p => p.Key).ToArray(), starts.Select(p => p.Start).ToArray(),
            validityEnd.HasValue, validityEnd.GetValueOrDefault()]);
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
                    rows[3] as string, rows.IsDBNull(4) ? null : rows.GetInt64(4)));
            }
        }
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        var assignmentKeys = assignments.Where(a => a.Market != null && a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, Market: a.Market!, AssignedAt: a.AssignedAt!.Value))
            .Distinct().ToArray();
        var effectiveNames = (await Read("""
            select p.equipment_id,p.market,p.assigned_at,n.name
            from unnest($1::text[], $2::text[], $3::bigint[]) p(equipment_id,market,assigned_at)
            join lateral (
                select name,expires_at from equipment_names
                where equipment_id=p.equipment_id and market=p.market and effective_from<=p.assigned_at
                order by effective_from desc limit 1
            ) n on n.expires_at is null or p.assigned_at<n.expires_at
            """, assignmentKeys.Select(p => p.EquipmentId).ToArray(),
            r => (Key: (r.GetString(0), r.GetString(1), r.GetInt64(2)), Name: r.GetString(3)),
            assignmentKeys.Select(p => p.Market).ToArray(),
            assignmentKeys.Select(p => p.AssignedAt).ToArray())).ToDictionary(n => n.Key, n => n.Name);
        var unitNames = await HistoryNames("unit_names", "equipment_id",
            assignments.Where(a => a.AssignedAt.HasValue)
                .Select(a => (a.EquipmentId, a.AssignedAt!.Value)).Distinct().ToArray());
        var marketNames = await HistoryNames("market_names", "market",
            assignments.Where(a => a.Market != null && a.AssignedAt.HasValue)
                .Select(a => (a.Market!, a.AssignedAt!.Value)).Distinct().ToArray());
        var equipmentTimes = assignments.Where(a => a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, a.AssignedAt!.Value)).Distinct().ToArray();
        var pools = await HistoryNames("equipment_pools", "equipment_id", equipmentTimes);
        var holds = await HistoryNames("equipment_holds", "equipment_id", equipmentTimes);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        string? AssignmentName(EquipmentAssignment assignment)
        {
            if (assignment.AssignedAt is long assignedAt)
            {
                if (assignment.Market is string market &&
                    effectiveNames.TryGetValue((assignment.EquipmentId, market, assignedAt), out var effectiveName))
                    return effectiveName;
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
                    a.AssignedAt is long holdTime ? holds.GetValueOrDefault((a.EquipmentId, holdTime)) : null)).ToArray());
    }

    async Task<Dictionary<(string Key, long AssignedAt), string>> HistoryNames(string table, string keyColumn,
        (string Key, long AssignedAt)[] requests)
    {
        return (await Read($"""
            select p.history_key,p.assigned_at,n.name
            from unnest($1::text[], $2::bigint[]) p(history_key,assigned_at)
            join lateral (
                select name,expires_at from {table}
                where {keyColumn}=p.history_key and effective_from<=p.assigned_at
                order by effective_from desc limit 1
            ) n on n.expires_at is null or p.assigned_at<n.expires_at
            """, requests.Select(p => p.Key).ToArray(),
            r => (Key: (r.GetString(0), r.GetInt64(1)), Name: r.GetString(2)),
            requests.Select(p => p.AssignedAt).ToArray())).ToDictionary(n => n.Key, n => n.Name);
    }
}
