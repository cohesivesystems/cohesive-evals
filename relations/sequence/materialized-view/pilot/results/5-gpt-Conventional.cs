using System.Data;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;
    const int SourceProbeLimit = SourceRowLimit + 1;

    readonly NpgsqlConnection sql;
    readonly IMongoCollection<Facility> facilities;
    readonly string name;
    readonly int size;
    readonly NpgsqlDataSource operators;
    readonly SemaphoreSlim sqlAccess = new(1, 1);

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.facilities = facilities;
        this.name = name;
        this.size = size;
        this.operators = operators;
    }

    static NpgsqlCommand Command(NpgsqlConnection connection, string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, connection);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    static async Task ExecuteAsync(NpgsqlConnection connection, string text, params object[] values)
    {
        await using var command = Command(connection, text, values);
        await command.ExecuteNonQueryAsync();
    }

    public async Task InitializeAsync()
    {
        await sqlAccess.WaitAsync();
        try
        {
            await using var transaction = await sql.BeginTransactionAsync();
            await ExecuteAsync(sql, "SELECT pg_advisory_xact_lock(hashtext('Load Search'), hashtext('Initialize'))");
            await ExecuteAsync(sql, """
                CREATE TABLE IF NOT EXISTS public.builds (
                    id uuid PRIMARY KEY,
                    name text NOT NULL,
                    last_root text
                );
                CREATE UNIQUE INDEX IF NOT EXISTS build_state ON public.builds (name, (last_root IS NULL));
                CREATE TABLE IF NOT EXISTS public.documents (
                    scope uuid REFERENCES public.builds (id) ON DELETE CASCADE,
                    root text COLLATE "C",
                    body jsonb NOT NULL,
                    PRIMARY KEY (scope, root)
                );
                CREATE TABLE IF NOT EXISTS public.facility_dependencies (
                    scope uuid,
                    root text COLLATE "C",
                    facility_id text COLLATE "C",
                    PRIMARY KEY (scope, root, facility_id),
                    FOREIGN KEY (scope, root) REFERENCES public.documents (scope, root) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS facility_dependencies_by_facility
                    ON public.facility_dependencies (scope, facility_id, root);
                """);
            await transaction.CommitAsync();
        }
        finally
        {
            sqlAccess.Release();
        }
    }

    static InvalidOperationException MissingPublication() => new("No published view.");

    async Task<Guid> PublishedAsync(NpgsqlConnection connection)
    {
        await using var command = Command(connection,
            "SELECT id FROM public.builds WHERE name=$1 AND last_root IS NULL", name);
        return await command.ExecuteScalarAsync() is Guid scope ? scope : throw MissingPublication();
    }

    public async Task<Document?> GetAsync(string id)
    {
        await sqlAccess.WaitAsync();
        try
        {
            await using var command = Command(sql, """
                SELECT d.body
                FROM public.builds b
                LEFT JOIN public.documents d ON d.scope=b.id AND d.root=$2
                WHERE b.name=$1 AND b.last_root IS NULL
                """, name, id);
            await using var row = await command.ExecuteReaderAsync();
            if (!await row.ReadAsync())
                throw MissingPublication();
            return row.IsDBNull(0) ? null : JsonSerializer.Deserialize<Document>(row.GetString(0));
        }
        finally
        {
            sqlAccess.Release();
        }
    }

    async Task LockWriterAsync(NpgsqlConnection connection)
    {
        await ExecuteAsync(connection, "SET search_path TO public");
        // The dedicated unpooled session holds this lock across page commits and releases it on close.
        await ExecuteAsync(connection, "SELECT pg_advisory_lock(hashtextextended($1, 0))", name);
    }

    static async Task<string[]> ReadKeysAsync(NpgsqlConnection connection, string text, params object[] values)
    {
        await using var command = Command(connection, text, values);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    async Task<(Guid Scope, string Cursor)> StartOrResumeAsync(NpgsqlConnection connection)
    {
        await using var command = Command(connection, """
            INSERT INTO builds (id, name, last_root) VALUES ($1, $2, '')
            ON CONFLICT (name, (last_root IS NULL)) DO UPDATE SET name=EXCLUDED.name
            RETURNING id, last_root
            """, Guid.NewGuid(), name);
        await using var row = await command.ExecuteReaderAsync();
        await row.ReadAsync();
        return (row.GetGuid(0), row.GetString(1));
    }

    public async Task BackfillAsync()
    {
        await using var connection = await operators.OpenConnectionAsync();
        await LockWriterAsync(connection);
        var (scope, cursor) = await StartOrResumeAsync(connection);

        while (true)
        {
            await using var page = await connection.BeginTransactionAsync();
            var ids = await ReadKeysAsync(connection,
                "SELECT id FROM loads WHERE id>$1 ORDER BY id LIMIT $2", cursor, size);
            if (ids.Length == 0)
            {
                await ExecuteAsync(connection, "DELETE FROM builds WHERE name=$1 AND last_root IS NULL", name);
                await ExecuteAsync(connection, "UPDATE builds SET last_root=NULL WHERE id=$1", scope);
                await page.CommitAsync();
                return;
            }

            await RefreshBatchAsync(connection, scope, ids);
            await ExecuteAsync(connection, "UPDATE builds SET last_root=$2 WHERE id=$1", scope, ids[^1]);
            await page.CommitAsync();
            cursor = ids[^1];
        }
    }

    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        await using var connection = await operators.OpenConnectionAsync();
        // Check before waiting for a writer so a first backfill in progress still rejects deliveries.
        await PublishedAsync(connection);
        await LockWriterAsync(connection);
        await using var change = await connection.BeginTransactionAsync(IsolationLevel.RepeatableRead);
        var scope = await PublishedAsync(connection);

        switch (after ?? before)
        {
            case Load:
                await RefreshRootsAsync(connection, scope, (before as Load)?.Id, (after as Load)?.Id);
                break;
            case Stop:
                await RefreshRootsAsync(connection, scope, (before as Stop)?.LoadId, (after as Stop)?.LoadId);
                break;
            case Facility facility:
                await RefreshFacilityOwnersAsync(connection, scope,
                    (before as Facility)?.Id ?? facility.Id, facility.Id);
                break;
            default:
                throw new ArgumentException("Unsupported change.");
        }
        await change.CommitAsync();
    }

    async Task RefreshRootsAsync(NpgsqlConnection connection, Guid scope, string? previous, string? current)
    {
        var roots = new[] { previous, current }.OfType<string>().Distinct(StringComparer.Ordinal);
        foreach (var batch in roots.Chunk(size))
            await RefreshBatchAsync(connection, scope, batch);
    }

    async Task RefreshFacilityOwnersAsync(NpgsqlConnection connection, Guid scope, string key, string otherKey)
    {
        // Current owners can be new, and published owners can still need an update after a Stop moves.
        // Each indexed branch only needs its first page of distinct owners to form the merged page.
        const string query = """
            SELECT DISTINCT owner.root
            FROM (SELECT $1::text AS id UNION SELECT $5::text) AS facility
            CROSS JOIN LATERAL (
                (SELECT DISTINCT s.load_id AS root
                 FROM stops s
                 WHERE s.facility_id=facility.id AND s.load_id>$2
                     AND EXISTS (SELECT 1 FROM loads l WHERE l.id=s.load_id)
                 ORDER BY s.load_id LIMIT $3)
                UNION ALL
                (SELECT d.root
                 FROM facility_dependencies d
                 WHERE d.scope=$4 AND d.facility_id=facility.id AND d.root>$2
                 ORDER BY d.root LIMIT $3)
            ) AS owner
            ORDER BY owner.root LIMIT $3
            """;

        var cursor = "";
        while (true)
        {
            var ids = await ReadKeysAsync(connection, query, key, cursor, size, scope, otherKey);
            if (ids.Length == 0)
                return;
            await RefreshBatchAsync(connection, scope, ids);
            cursor = ids[^1];
        }
    }

    static async Task<Dictionary<string, string>> ReadLoadsAsync(NpgsqlConnection connection, string[] ids)
    {
        var loads = new Dictionary<string, string>(StringComparer.Ordinal);
        await using var command = Command(connection, "SELECT id, reference FROM loads WHERE id=ANY($1)", (object)ids);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
            loads.Add(rows.GetString(0), rows.GetString(1));
        return loads;
    }

    static async Task<List<Stop>> ReadStopsAsync(NpgsqlConnection connection, string[] owners)
    {
        List<Stop> stops = [];
        if (owners.Length == 0)
            return stops;

        await using var command = Command(connection, """
            SELECT id, load_id, sequence, facility_id FROM stops WHERE load_id=ANY($1)
            ORDER BY sequence, id LIMIT $2
            """, owners, SourceProbeLimit);
        await using var rows = await command.ExecuteReaderAsync();
        while (await rows.ReadAsync())
        {
            if (stops.Count == SourceRowLimit)
                throw new InvalidOperationException("Stop page exceeds the source row limit.");
            stops.Add(new Stop(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
        }
        return stops;
    }

    async Task<Dictionary<string, string>> ReadFacilityNamesAsync(List<Stop> stops)
    {
        if (stops.Count == 0)
            return new Dictionary<string, string>(StringComparer.Ordinal);

        var ids = stops.Select(s => s.FacilityId).Distinct(StringComparer.Ordinal).ToArray();
        var filter = Builders<Facility>.Filter.In(f => f.Id, ids);
        var matches = await facilities.Find(filter).Limit(SourceProbeLimit).ToListAsync();
        if (matches.Count > SourceRowLimit)
            throw new InvalidOperationException("Facility page exceeds the source row limit.");
        return matches.ToDictionary(f => f.Id, f => f.Name, StringComparer.Ordinal);
    }

    async Task RefreshBatchAsync(NpgsqlConnection connection, Guid scope, string[] ids)
    {
        var loads = await ReadLoadsAsync(connection, ids);
        var existing = loads.Keys.ToArray();
        var stops = await ReadStopsAsync(connection, existing);
        var names = await ReadFacilityNamesAsync(stops);

        var missing = ids.Where(id => !loads.ContainsKey(id)).ToArray();
        if (missing.Length != 0)
            await ExecuteAsync(connection, "DELETE FROM documents WHERE scope=$1 AND root=ANY($2)", scope, missing);
        if (existing.Length == 0)
            return;

        var stopsByLoad = stops.ToLookup(s => s.LoadId, StringComparer.Ordinal);
        var documents = loads.Select(load => new Document(load.Key, load.Value,
            stopsByLoad[load.Key].Select(stop => new Item(stop.Id, stop.Sequence,
                names.GetValueOrDefault(stop.FacilityId))).ToArray()));

        await ExecuteAsync(connection, """
            INSERT INTO documents (scope, root, body)
            SELECT $1, doc.body->>'Id', doc.body FROM jsonb_array_elements($2::jsonb) AS doc(body)
            ON CONFLICT (scope, root) DO UPDATE SET body=EXCLUDED.body
            """, scope, JsonSerializer.Serialize(documents));

        await ExecuteAsync(connection,
            "DELETE FROM facility_dependencies WHERE scope=$1 AND root=ANY($2)", scope, existing);
        if (stops.Count != 0)
        {
            await ExecuteAsync(connection, """
                INSERT INTO facility_dependencies (scope, root, facility_id)
                SELECT DISTINCT $1, edge.root, edge.facility_id
                FROM unnest($2::text[], $3::text[]) AS edge(root, facility_id)
                """, scope, stops.Select(s => s.LoadId).ToArray(), stops.Select(s => s.FacilityId).ToArray());
        }
    }
}
