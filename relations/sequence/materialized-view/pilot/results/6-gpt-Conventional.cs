using System.Data;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;
    const string SearchPath = "set local search_path = public, pg_temp";
    const string FacilityOwners = """
        select distinct s.load_id from stops s join loads l on l.id=s.load_id
        where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3
        """;
    const string CarrierOwners = """
        select id from loads where carrier_id=$1 and id>$2 order by id limit $3
        """;

    readonly NpgsqlConnection sql;
    readonly IMongoCollection<Facility> facilities;
    readonly string name;
    readonly int size;
    readonly NpgsqlDataSource operators;
    readonly SemaphoreSlim primarySession = new(1);

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.facilities = facilities;
        this.name = name;
        this.size = size;
        this.operators = operators;
    }

    public async Task InitializeAsync()
    {
        await primarySession.WaitAsync();
        try
        {
            await using var initialization = await sql.BeginTransactionAsync();
            await ExecuteAsync("select pg_advisory_xact_lock(hashtext('load search schema'), 0)");
            await ExecuteAsync("""
                create table if not exists public.builds(
                    id uuid primary key, name text collate "C" not null, last_root text);
                create unique index if not exists build_state on public.builds(name,(last_root is null));
                create table if not exists public.documents(
                    scope uuid references public.builds(id) on delete cascade, root text collate "C",
                    body jsonb not null, primary key(scope,root));
                """);
            await initialization.CommitAsync();
        }
        finally
        {
            primarySession.Release();
        }
    }

    public async Task<Document?> GetAsync(string id)
    {
        if (!primarySession.Wait(0))
        {
            await using var readSession = await operators.OpenConnectionAsync();
            return await ReadPublishedAsync(readSession, id);
        }

        try
        {
            return await ReadPublishedAsync(sql, id);
        }
        finally
        {
            primarySession.Release();
        }
    }

    async Task<Document?> ReadPublishedAsync(NpgsqlConnection session, string id)
    {
        await using var command = Command(session, """
            select d.body from public.builds b
            left join public.documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        if (body is null)
            throw new InvalidOperationException("No published view.");

        return body is DBNull ? null : JsonSerializer.Deserialize<Document>((string)body);
    }

    public Task BackfillAsync() => WithViewLockAsync(BackfillCoreAsync);

    async Task BackfillCoreAsync()
    {
        // An empty cursor starts a build. A null cursor is reserved for published builds.
        Guid scope;
        string cursor;
        await using (var command = Command(sql, """
            insert into public.builds(id,name,last_root) values($1,$2,'')
            on conflict(name,(last_root is null)) do update set name=excluded.name
            returning id,last_root
            """, Guid.NewGuid(), name))
        await using (var row = await command.ExecuteReaderAsync())
        {
            await row.ReadAsync();
            scope = row.GetGuid(0);
            cursor = row.GetString(1);
        }

        while (true)
        {
            await using var page = await sql.BeginTransactionAsync();
            await ExecuteAsync(SearchPath);
            var ids = await ReadKeysAsync("select id from loads where id>$1 order by id limit $2", cursor, size);
            if (ids.Length == 0)
            {
                await ExecuteAsync("delete from public.builds where name=$1 and last_root is null", name);
                await ExecuteAsync("update public.builds set last_root=null where id=$1", scope);
                await page.CommitAsync();
                return;
            }

            await RefreshAsync(scope, ids);
            await ExecuteAsync("update public.builds set last_root=$2 where id=$1", scope, ids[^1]);
            await page.CommitAsync();
            cursor = ids[^1];
        }
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        WithViewLockAsync(() => ApplyChangeAsync(before, after));

    async Task ApplyChangeAsync<T>(T? before, T? after) where T : class
    {
        await using var change = await sql.BeginTransactionAsync(IsolationLevel.RepeatableRead);
        await using var published = Command(sql,
            "select id from public.builds where name=$1 and last_root is null", name);
        if (await published.ExecuteScalarAsync() is not Guid scope)
            throw new InvalidOperationException("No published view.");

        await ExecuteAsync(SearchPath);
        switch (after ?? before)
        {
            case Load:
                await RefreshRootsAsync(scope, ChangedKeys((before as Load)?.Id, (after as Load)?.Id));
                break;
            case Stop:
                await RefreshRootsAsync(scope, ChangedKeys((before as Stop)?.LoadId, (after as Stop)?.LoadId));
                break;
            case Facility:
                await RefreshOwnersAsync(scope, FacilityOwners,
                    ChangedKeys((before as Facility)?.Id, (after as Facility)?.Id));
                break;
            case Carrier:
                await RefreshOwnersAsync(scope, CarrierOwners,
                    ChangedKeys((before as Carrier)?.Id, (after as Carrier)?.Id));
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    static string[] ChangedKeys(string? before, string? after) =>
        new[] { before, after }.OfType<string>().Distinct(StringComparer.Ordinal).ToArray();

    async Task RefreshRootsAsync(Guid scope, string[] roots)
    {
        foreach (var batch in roots.Chunk(size))
            await RefreshAsync(scope, batch);
    }

    async Task RefreshOwnersAsync(Guid scope, string query, string[] keys)
    {
        string cursor = "";
        while (true)
        {
            var roots = await ReadKeysAsync(query, keys[0], cursor, size);
            if (keys.Length == 2)
            {
                // Take one page from the union so a shared owner is refreshed only once.
                var other = await ReadKeysAsync(query, keys[1], cursor, size);
                roots = roots.Concat(other).Distinct(StringComparer.Ordinal)
                    .Order(StringComparer.Ordinal).Take(size).ToArray();
            }
            if (roots.Length == 0)
                return;

            await RefreshAsync(scope, roots);
            cursor = roots[^1];
        }
    }

    async Task RefreshAsync(Guid scope, string[] ids)
    {
        var loads = await ReadLoadsAsync(ids);
        var existing = loads.Select(load => load.Id).ToArray();
        if (existing.Length > 0)
        {
            var stops = await ReadStopsAsync(existing);
            var carrierNames = await ReadCarrierNamesAsync(loads);
            var facilityNames = await ReadFacilityNamesAsync(stops);
            var stopsByLoad = stops.OrderBy(stop => stop.Sequence).ThenBy(stop => stop.Id, StringComparer.Ordinal)
                .ToLookup(stop => stop.LoadId, StringComparer.Ordinal);
            var documents = loads.Select(load => new Document(load.Id, load.Reference,
                stopsByLoad[load.Id].Select(stop => new Item(stop.Id, stop.Sequence,
                    facilityNames.GetValueOrDefault(stop.FacilityId))).ToArray(),
                load.CarrierId is { } carrierId ? carrierNames.GetValueOrDefault(carrierId) : null));

            await ExecuteAsync("""
                INSERT INTO documents (scope, root, body)
                select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) as page(doc)
                on conflict (scope,root) do update set body=excluded.body
                """, scope, JsonSerializer.Serialize(documents));
        }

        if (existing.Length < ids.Length)
        {
            var missing = ids.Except(existing, StringComparer.Ordinal).ToArray();
            await ExecuteAsync("delete from documents where scope=$1 and root=any($2)", scope, missing);
        }
    }

    async Task<List<Load>> ReadLoadsAsync(string[] ids)
    {
        await using var command = Command(sql,
            "select id,reference,carrier_id from loads where id=any($1)", (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        List<Load> loads = [];
        while (await rows.ReadAsync())
            loads.Add(new Load(rows.GetString(0), rows.GetString(1),
                rows.IsDBNull(2) ? null : rows.GetString(2)));
        return loads;
    }

    async Task<List<Stop>> ReadStopsAsync(string[] owners)
    {
        await using var command = Command(sql, """
            select id,load_id,sequence,facility_id from stops where load_id=any($1) limit $2
            """, owners, SourceRowLimit + 1);
        await using var rows = await command.ExecuteReaderAsync();
        List<Stop> stops = [];
        while (await rows.ReadAsync())
        {
            if (stops.Count == SourceRowLimit)
                throw new InvalidOperationException("Stop page exceeds the source row limit.");
            stops.Add(new Stop(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
        }
        return stops;
    }

    async Task<Dictionary<string, string?>> ReadCarrierNamesAsync(List<Load> loads)
    {
        var keys = loads.Select(load => load.CarrierId).OfType<string>().Distinct(StringComparer.Ordinal).ToArray();
        Dictionary<string, string?> names = new(StringComparer.Ordinal);
        if (keys.Length == 0)
            return names;

        await using var command = Command(sql, "select id,name from carriers where id=any($1)", (object)keys);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
            names.Add(rows.GetString(0), rows.IsDBNull(1) ? null : rows.GetString(1));
        return names;
    }

    async Task<Dictionary<string, string>> ReadFacilityNamesAsync(List<Stop> stops)
    {
        var keys = stops.Select(stop => stop.FacilityId).Distinct(StringComparer.Ordinal).ToArray();
        if (keys.Length == 0)
            return new Dictionary<string, string>(StringComparer.Ordinal);

        var matches = await facilities.Find(Builders<Facility>.Filter.In(facility => facility.Id, keys))
            .Limit(SourceRowLimit + 1).ToListAsync();
        if (matches.Count > SourceRowLimit)
            throw new InvalidOperationException("Facility page exceeds the source row limit.");

        return matches.ToDictionary(facility => facility.Id, facility => facility.Name, StringComparer.Ordinal);
    }

    async Task WithViewLockAsync(Func<Task> operation)
    {
        await primarySession.WaitAsync();
        try
        {
            // The unpooled session holds the lock across page commits and releases it on close.
            await using var lease = await operators.OpenConnectionAsync();
            await using var command = Command(lease,
                "select pg_advisory_lock(hashtextextended('load search:' || $1, 0))", name);
            await command.ExecuteNonQueryAsync();
            await operation();
        }
        finally
        {
            primarySession.Release();
        }
    }

    async Task<string[]> ReadKeysAsync(string query, params object[] args)
    {
        await using var command = Command(sql, query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    async Task ExecuteAsync(string text, params object[] values)
    {
        await using var command = Command(sql, text, values);
        await command.ExecuteNonQueryAsync();
    }

    static NpgsqlCommand Command(NpgsqlConnection session, string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, session);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }
}
