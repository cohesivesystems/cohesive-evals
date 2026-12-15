using System.Text.Json;
using MongoDB.Driver;
using Npgsql;
using NpgsqlTypes;

public sealed class Search : ISearch
{
    private const int StopRowLimit = 100;

    private readonly NpgsqlConnection _sql;
    private readonly NpgsqlDataSource _operators;
    private readonly string _name;
    private readonly int _pageSize;
    private readonly SemaphoreSlim _connectionGate = new(1, 1);

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        _sql = sql;
        _operators = operators;
        _name = name;
        _pageSize = size;
    }

    public async Task InitializeAsync()
    {
        await _connectionGate.WaitAsync();
        try
        {
            await using var transaction = await _sql.BeginTransactionAsync();
            await using var initializeLock = new NpgsqlCommand(
                "SELECT pg_advisory_xact_lock(hashtext('public.builds initialization'), 0)",
                _sql, transaction);
            await initializeLock.ExecuteNonQueryAsync();

            await using var command = new NpgsqlCommand("""
                CREATE TABLE IF NOT EXISTS public.builds (
                    id uuid PRIMARY KEY,
                    name text NOT NULL,
                    last_root text
                );
                CREATE TABLE IF NOT EXISTS public.documents (
                    scope uuid REFERENCES public.builds(id),
                    root text,
                    body jsonb NOT NULL,
                    PRIMARY KEY (scope, root)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS builds_published_name
                    ON public.builds (name) WHERE last_root IS NULL;
                """, _sql, transaction);
            await command.ExecuteNonQueryAsync();
            await transaction.CommitAsync();
        }
        finally
        {
            _connectionGate.Release();
        }
    }

    public async Task BackfillAsync()
    {
        await _connectionGate.WaitAsync();
        try
        {
            var build = Guid.NewGuid();
            await using (var create = new NpgsqlCommand(
                "INSERT INTO public.builds (id, name, last_root) VALUES ($1, $2, '')", _sql))
            {
                create.Parameters.AddWithValue(NpgsqlDbType.Uuid, build);
                create.Parameters.AddWithValue(NpgsqlDbType.Text, _name);
                await create.ExecuteNonQueryAsync();
            }

            var cursor = string.Empty;
            while (true)
            {
                await using var transaction = await _sql.BeginTransactionAsync();
                var roots = await ReadPageKeysAsync(cursor, transaction);
                if (roots.Length != 0)
                {
                    await RefreshBatchAsync(build, roots, transaction);
                    cursor = roots[^1];
                    await SetLastRootAsync(build, cursor, transaction);
                }

                await transaction.CommitAsync();
                if (roots.Length == 0)
                    break;
            }

            await PublishAsync(build);
        }
        finally
        {
            _connectionGate.Release();
        }
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = _operators.CreateCommand("""
            SELECT d.body::text
            FROM public.builds AS b
            LEFT JOIN public.documents AS d ON d.scope = b.id AND d.root = $2
            WHERE b.name = $1 AND b.last_root IS NULL
            """);
        command.Parameters.AddWithValue(NpgsqlDbType.Text, _name);
        command.Parameters.AddWithValue(NpgsqlDbType.Text, id);
        try
        {
            await using var reader = await command.ExecuteReaderAsync();
            if (await reader.ReadAsync())
                return reader.IsDBNull(0) ? null : JsonSerializer.Deserialize<Document>(reader.GetString(0));
        }
        catch (PostgresException exception) when (exception.SqlState == PostgresErrorCodes.UndefinedTable)
        {
            throw new InvalidOperationException($"No build has been published for '{_name}'.", exception);
        }

        throw new InvalidOperationException($"No build has been published for '{_name}'.");
    }

    private async Task<string[]> ReadPageKeysAsync(string cursor, NpgsqlTransaction transaction)
    {
        await using var command = new NpgsqlCommand("""
            SELECT id FROM public.loads WHERE id > $1 ORDER BY id LIMIT $2
            """, _sql, transaction);
        command.Parameters.AddWithValue(NpgsqlDbType.Text, cursor);
        command.Parameters.AddWithValue(NpgsqlDbType.Integer, _pageSize);

        var roots = new List<string>();
        await using var reader = await command.ExecuteReaderAsync();
        while (await reader.ReadAsync())
            roots.Add(reader.GetString(0));
        return roots.ToArray();
    }

    private async Task RefreshBatchAsync(Guid build, string[] roots, NpgsqlTransaction transaction)
    {
        var loads = new List<Load>(roots.Length);
        await using (var command = new NpgsqlCommand(
            "SELECT id, reference FROM public.loads WHERE id=ANY($1) ORDER BY id", _sql, transaction))
        {
            command.Parameters.AddWithValue(NpgsqlDbType.Array | NpgsqlDbType.Text, roots);
            await using var reader = await command.ExecuteReaderAsync();
            while (await reader.ReadAsync())
                loads.Add(new Load(reader.GetString(0), reader.IsDBNull(1) ? null! : reader.GetString(1)));
        }

        if (loads.Count == 0)
            return;

        var existingRoots = loads.Select(load => load.Id).ToArray();
        var stopsByRoot = await ReadStopsAsync(existingRoots, transaction);
        var bodies = new string[loads.Count];
        for (var i = 0; i < loads.Count; i++)
        {
            var load = loads[i];
            IReadOnlyList<Item> stops = stopsByRoot.TryGetValue(load.Id, out var items)
                ? items
                : Array.Empty<Item>();
            bodies[i] = JsonSerializer.Serialize(new Document(load.Id, load.Reference, stops));
        }

        // Resolve the unqualified insert target within the page transaction.
        await using (var searchPath = new NpgsqlCommand(
            "SET LOCAL search_path TO public, pg_temp", _sql, transaction))
        {
            await searchPath.ExecuteNonQueryAsync();
        }

        await using var insert = new NpgsqlCommand("""
            INSERT INTO documents (scope, root, body)
            SELECT $1, page.root, page.body::jsonb
            FROM unnest($2, $3) AS page(root, body)
            ON CONFLICT (scope, root) DO UPDATE SET body = EXCLUDED.body
            """, _sql, transaction);
        insert.Parameters.AddWithValue(NpgsqlDbType.Uuid, build);
        insert.Parameters.AddWithValue(NpgsqlDbType.Array | NpgsqlDbType.Text, existingRoots);
        insert.Parameters.AddWithValue(NpgsqlDbType.Array | NpgsqlDbType.Text, bodies);
        await insert.ExecuteNonQueryAsync();
    }

    private async Task<Dictionary<string, List<Item>>> ReadStopsAsync(
        string[] roots, NpgsqlTransaction transaction)
    {
        await using var command = new NpgsqlCommand("""
            SELECT id, load_id, sequence FROM public.stops WHERE load_id=ANY($1) LIMIT $2
            """, _sql, transaction);
        command.Parameters.AddWithValue(NpgsqlDbType.Array | NpgsqlDbType.Text, roots);
        command.Parameters.AddWithValue(NpgsqlDbType.Integer, StopRowLimit + 1);

        var stopsByRoot = new Dictionary<string, List<Item>>(StringComparer.Ordinal);
        await using var reader = await command.ExecuteReaderAsync();
        var count = 0;
        while (await reader.ReadAsync())
        {
            if (++count > StopRowLimit)
                throw new InvalidOperationException("The page exceeds the Stops source row limit.");

            var root = reader.GetString(1);
            if (!stopsByRoot.TryGetValue(root, out var stops))
            {
                stops = new List<Item>();
                stopsByRoot.Add(root, stops);
            }
            stops.Add(new Item(reader.GetString(0), reader.GetInt32(2)));
        }

        foreach (var stops in stopsByRoot.Values)
        {
            stops.Sort(static (left, right) =>
            {
                var bySequence = left.Sequence.CompareTo(right.Sequence);
                return bySequence == 0 ? StringComparer.Ordinal.Compare(left.Id, right.Id) : bySequence;
            });
        }
        return stopsByRoot;
    }

    private async Task SetLastRootAsync(Guid build, string? lastRoot, NpgsqlTransaction transaction)
    {
        await using var command = new NpgsqlCommand(
            "UPDATE public.builds SET last_root = $2 WHERE id = $1 AND last_root IS NOT NULL",
            _sql, transaction);
        command.Parameters.AddWithValue(NpgsqlDbType.Uuid, build);
        command.Parameters.AddWithValue(NpgsqlDbType.Text, (object?)lastRoot ?? DBNull.Value);
        if (await command.ExecuteNonQueryAsync() != 1)
            throw new InvalidOperationException($"The build for '{_name}' is no longer in progress.");
    }

    private async Task PublishAsync(Guid build)
    {
        await using var transaction = await _sql.BeginTransactionAsync();
        await using var publicationLock = new NpgsqlCommand(
            "SELECT pg_advisory_xact_lock(hashtext('public.builds publication'), hashtext($1))",
            _sql, transaction);
        publicationLock.Parameters.AddWithValue(NpgsqlDbType.Text, _name);
        await publicationLock.ExecuteNonQueryAsync();

        await using var deleteDocuments = new NpgsqlCommand("""
            DELETE FROM public.documents AS d USING public.builds AS b
            WHERE d.scope = b.id AND b.name = $1 AND b.last_root IS NULL
            """, _sql, transaction);
        deleteDocuments.Parameters.AddWithValue(NpgsqlDbType.Text, _name);
        await deleteDocuments.ExecuteNonQueryAsync();

        await using var deleteBuild = new NpgsqlCommand(
            "DELETE FROM public.builds WHERE name = $1 AND last_root IS NULL", _sql, transaction);
        deleteBuild.Parameters.AddWithValue(NpgsqlDbType.Text, _name);
        await deleteBuild.ExecuteNonQueryAsync();

        await SetLastRootAsync(build, null, transaction);
        await transaction.CommitAsync();
    }
}
