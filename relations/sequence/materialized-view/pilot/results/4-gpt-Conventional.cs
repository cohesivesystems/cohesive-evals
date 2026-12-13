using System.Data;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;

    readonly NpgsqlConnection sql;
    readonly IMongoCollection<Facility> facilities;
    readonly string name;
    readonly int size;
    readonly NpgsqlDataSource operators;
    readonly SemaphoreSlim session = new(1);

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

    NpgsqlCommand Command(string text, params object[] values) => Command(sql, text, values);

    async Task ExecuteAsync(string text, params object[] values)
    {
        await using var command = Command(text, values);
        await command.ExecuteNonQueryAsync();
    }

    public async Task InitializeAsync()
    {
        await session.WaitAsync();
        try
        {
            await using var schema = await sql.BeginTransactionAsync();
            // Use the two-integer lock namespace for schema creation.
            await ExecuteAsync("SELECT pg_advisory_xact_lock($1, $2)", 708231, 1);
            await ExecuteAsync("""
                CREATE TABLE IF NOT EXISTS public.builds (
                    id uuid PRIMARY KEY, name text NOT NULL, last_root text);
                CREATE UNIQUE INDEX IF NOT EXISTS build_state
                    ON public.builds (name, (last_root IS NULL));
                CREATE TABLE IF NOT EXISTS public.documents (
                    scope uuid REFERENCES public.builds (id) ON DELETE CASCADE,
                    root text, body jsonb NOT NULL,
                    PRIMARY KEY (scope, root));
                """);
            await schema.CommitAsync();
        }
        finally
        {
            session.Release();
        }
    }

    static InvalidOperationException NotPublished() => new("No view has been published.");

    async Task<Guid> PublishedAsync(NpgsqlConnection connection)
    {
        await using var command = Command(connection,
            "SELECT id FROM public.builds WHERE name=$1 AND last_root IS NULL", name);
        return await command.ExecuteScalarAsync() is Guid id ? id : throw NotPublished();
    }

    public async Task<Document?> GetAsync(string id)
    {
        if (session.Wait(0))
        {
            try
            {
                return await ReadDocumentAsync(sql, id);
            }
            finally
            {
                session.Release();
            }
        }

        await using var connection = await operators.OpenConnectionAsync();
        return await ReadDocumentAsync(connection, id);
    }

    async Task<Document?> ReadDocumentAsync(NpgsqlConnection connection, string id)
    {
        await using var command = Command(connection, """
            SELECT documents.body FROM public.builds
            LEFT JOIN public.documents ON documents.scope=builds.id AND documents.root=$2
            WHERE builds.name=$1 AND builds.last_root IS NULL
            """, name, id);
        await using var rows = await command.ExecuteReaderAsync();
        if (!await rows.ReadAsync())
            throw NotPublished();
        return rows.IsDBNull(0) ? null : JsonSerializer.Deserialize<Document>(rows.GetString(0));
    }

    async Task WriteAsync(Func<Task> write, bool requiresPublication)
    {
        await using var operation = await operators.OpenConnectionAsync();
        if (requiresPublication)
            await PublishedAsync(operation);

        // Keep the lock across page commits. Closing the unpooled session releases it.
        await using (var command = Command(operation,
            "SELECT pg_advisory_lock(hashtextextended($1, 0))", name))
            await command.ExecuteNonQueryAsync();

        await session.WaitAsync();
        try
        {
            await write();
        }
        finally
        {
            session.Release();
        }
    }

    async Task<string[]> ReadKeysAsync(string query, params object[] values)
    {
        await using var command = Command(query, values);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    public Task BackfillAsync() => WriteAsync(BuildAsync, requiresPublication: false);

    async Task BuildAsync()
    {
        var scope = Guid.NewGuid();
        var cursor = "";
        await using (var start = await sql.BeginTransactionAsync())
        {
            await ExecuteAsync("DELETE FROM public.builds WHERE name=$1 AND last_root IS NOT NULL", name);
            await ExecuteAsync("INSERT INTO public.builds (id, name, last_root) VALUES ($1, $2, $3)",
                scope, name, cursor);
            await start.CommitAsync();
        }

        while (true)
        {
            var ids = await ReadKeysAsync("SELECT id FROM loads WHERE id>$1 ORDER BY id LIMIT $2",
                cursor, size);
            if (ids.Length == 0)
                break;

            await using var page = await sql.BeginTransactionAsync();
            await RefreshAsync(scope, ids);
            cursor = ids[^1];
            await ExecuteAsync("UPDATE public.builds SET last_root=$2 WHERE id=$1", scope, cursor);
            await page.CommitAsync();
            if (ids.Length < size)
                break;
        }

        await using var publish = await sql.BeginTransactionAsync();
        await ExecuteAsync("DELETE FROM public.builds WHERE name=$1 AND last_root IS NULL", name);
        await ExecuteAsync("UPDATE public.builds SET last_root=NULL WHERE id=$1", scope);
        await publish.CommitAsync();
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        WriteAsync(async () =>
        {
            await using var change = await sql.BeginTransactionAsync(IsolationLevel.RepeatableRead);
            var scope = await PublishedAsync(sql);
            switch (after ?? before)
            {
                case Load:
                    var roots = new[] { before, after }.OfType<Load>().Select(load => load.Id);
                    foreach (var batch in roots.Distinct(StringComparer.Ordinal).Chunk(size))
                        await RefreshAsync(scope, batch);
                    break;
                case Stop:
                    var owners = new[] { before, after }.OfType<Stop>().Select(stop => stop.LoadId);
                    foreach (var batch in owners.Distinct(StringComparer.Ordinal).Chunk(size))
                        await RefreshAsync(scope, batch);
                    break;
                case Facility facility:
                    var affected = FacilityOwnersAsync(facility.Id);
                    if (before is Facility previous && previous.Id != facility.Id)
                        affected = MergeOwnersAsync(affected, FacilityOwnersAsync(previous.Id));
                    await foreach (var batch in affected.Chunk(size))
                        await RefreshAsync(scope, batch);
                    break;
                default:
                    throw new ArgumentException("Unsupported change.");
            }
            await change.CommitAsync();
        }, requiresPublication: true);

    async IAsyncEnumerable<string> FacilityOwnersAsync(string facilityId)
    {
        var cursor = "";
        while (true)
        {
            var owners = await ReadKeysAsync("""
                SELECT DISTINCT load_id FROM stops
                WHERE facility_id=$1 AND load_id>$2
                ORDER BY load_id LIMIT $3
                """, facilityId, cursor, size);
            foreach (var owner in owners)
                yield return owner;
            if (owners.Length < size)
                yield break;
            cursor = owners[^1];
        }
    }

    static async IAsyncEnumerable<string> MergeOwnersAsync(
        IAsyncEnumerable<string> first, IAsyncEnumerable<string> second)
    {
        await using var left = first.GetAsyncEnumerator();
        await using var right = second.GetAsyncEnumerator();
        var hasLeft = await left.MoveNextAsync();
        var hasRight = await right.MoveNextAsync();
        while (hasLeft || hasRight)
        {
            var order = !hasLeft ? 1 : !hasRight ? -1 :
                StringComparer.Ordinal.Compare(left.Current, right.Current);
            yield return order <= 0 ? left.Current : right.Current;
            if (order <= 0)
                hasLeft = await left.MoveNextAsync();
            if (order >= 0)
                hasRight = await right.MoveNextAsync();
        }
    }

    async Task RefreshAsync(Guid scope, string[] ids)
    {
        var loads = new Dictionary<string, string>(StringComparer.Ordinal);
        await using (var command = Command("SELECT id,reference FROM loads WHERE id=ANY($1)", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                loads.Add(rows.GetString(0), rows.GetString(1));

        if (loads.Count > 0)
        {
            var stops = await ReadStopsAsync(ids.Where(loads.ContainsKey).ToArray());
            var names = await ReadFacilityNamesAsync(stops);
            var byLoad = stops
                .OrderBy(stop => stop.Sequence)
                .ThenBy(stop => stop.Id, StringComparer.Ordinal)
                .ToLookup(stop => stop.LoadId, StringComparer.Ordinal);
            var documents = loads.Select(load => new Document(load.Key, load.Value,
                byLoad[load.Key].Select(stop => new Item(stop.Id, stop.Sequence,
                    names.GetValueOrDefault(stop.FacilityId))).ToArray()));
            await ExecuteAsync("""
                INSERT INTO documents (scope, root, body)
                SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) AS entries(doc)
                ON CONFLICT (scope, root) DO UPDATE SET body=excluded.body
                """, scope, JsonSerializer.Serialize(documents));
        }

        if (loads.Count != ids.Length)
        {
            var missing = ids.Where(id => !loads.ContainsKey(id)).ToArray();
            await ExecuteAsync("DELETE FROM public.documents WHERE scope=$1 AND root=ANY($2)", scope, missing);
        }
    }

    async Task<List<Stop>> ReadStopsAsync(string[] owners)
    {
        await using var command = Command("""
            SELECT id,load_id,sequence,facility_id FROM stops WHERE load_id=ANY($1)
            LIMIT $2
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

    async Task<Dictionary<string, string>> ReadFacilityNamesAsync(List<Stop> stops)
    {
        var names = new Dictionary<string, string>(StringComparer.Ordinal);
        if (stops.Count == 0)
            return names;

        var ids = stops.Select(stop => stop.FacilityId).Distinct(StringComparer.Ordinal).ToArray();
        var filter = Builders<Facility>.Filter.In(facility => facility.Id, ids);
        using var cursor = await facilities.Find(filter).Limit(SourceRowLimit + 1).ToCursorAsync();
        while (await cursor.MoveNextAsync())
            foreach (var facility in cursor.Current)
            {
                if (names.Count == SourceRowLimit)
                    throw new InvalidOperationException("Facility page exceeds the source row limit.");
                names.Add(facility.Id, facility.Name);
            }
        return names;
    }
}
