using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private const int SourceRowLimit = 100;

    private readonly NpgsqlConnection _sql;
    private readonly NpgsqlDataSource _operators;
    private readonly string _name;
    private readonly int _size;
    private readonly SemaphoreSlim _backfillGate = new(1, 1);

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        _sql = sql;
        _operators = operators;
        _name = name;
        _size = size;
    }

    public async Task InitializeAsync()
    {
        await using var connection = await _operators.OpenConnectionAsync();
        await using var transaction = await connection.BeginTransactionAsync();
        await LockAsync(transaction, "Search storage initialization");
        await ExecuteAsync(connection, transaction, """
            CREATE TABLE IF NOT EXISTS public.builds (
                id uuid PRIMARY KEY,
                name text NOT NULL,
                last_root text
            );
            CREATE UNIQUE INDEX IF NOT EXISTS builds_published_name_idx
                ON public.builds (name) WHERE last_root IS NULL;
            CREATE TABLE IF NOT EXISTS public.documents (
                scope uuid REFERENCES public.builds (id) ON DELETE CASCADE,
                root text,
                body jsonb NOT NULL,
                PRIMARY KEY (scope, root)
            );
            """, []);
        await transaction.CommitAsync();
    }

    public async Task BackfillAsync()
    {
        await _backfillGate.WaitAsync();
        try
        {
            var scope = Guid.NewGuid();
            var cursor = string.Empty;
            await ExecuteAsync(_sql, null,
                "INSERT INTO public.builds (id, name, last_root) VALUES ($1, $2, $3)",
                [scope, _name, cursor]);

            while (true)
            {
                await using var transaction = await _sql.BeginTransactionAsync();
                var roots = await ReadPageAsync(transaction, cursor);
                if (roots.Length > 0)
                {
                    await RefreshBatchAsync(transaction, scope, roots);
                    cursor = roots[^1];
                    await ExecuteAsync(_sql, transaction,
                        "UPDATE public.builds SET last_root = $1 WHERE id = $2", [cursor, scope]);
                }

                await transaction.CommitAsync();
                if (roots.Length < _size)
                    break;
            }

            await PublishAsync(scope);
        }
        finally
        {
            _backfillGate.Release();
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
        command.Parameters.Add(new NpgsqlParameter { Value = _name });
        command.Parameters.Add(new NpgsqlParameter { Value = id });

        object? body;
        try
        {
            body = await command.ExecuteScalarAsync();
        }
        catch (PostgresException error) when (error.SqlState == PostgresErrorCodes.UndefinedTable)
        {
            throw new InvalidOperationException($"Search view '{_name}' has not been published.", error);
        }

        if (body is null)
            throw new InvalidOperationException($"Search view '{_name}' has not been published.");

        return body is DBNull ? null : JsonSerializer.Deserialize<Document>((string)body);
    }

    private async Task<string[]> ReadPageAsync(NpgsqlTransaction transaction, string cursor)
    {
        await using var command = CreateCommand(_sql, transaction,
            "SELECT id FROM public.loads WHERE id > $1 ORDER BY id LIMIT $2", [cursor, _size]);
        await using var reader = await command.ExecuteReaderAsync();
        var roots = new List<string>();
        while (await reader.ReadAsync())
            roots.Add(reader.GetString(0));

        return roots.ToArray();
    }

    private async Task RefreshBatchAsync(NpgsqlTransaction transaction, Guid scope, string[] roots)
    {
        var loads = await ReadLoadsAsync(transaction, roots);
        var existingRoots = loads.Select(load => load.Id).ToArray();
        if (existingRoots.Length > 0)
        {
            var stops = await ReadStopsAsync(transaction, existingRoots);
            var bodies = loads.Select(load =>
            {
                var items = stops[load.Id]
                    .OrderBy(stop => stop.Sequence)
                    .ThenBy(stop => stop.Id, StringComparer.Ordinal)
                    .ToArray();
                return JsonSerializer.Serialize(new Document(load.Id, load.Reference, items));
            }).ToArray();

            // Keep the required unqualified INSERT scoped to the public table.
            await ExecuteAsync(_sql, transaction, "SET LOCAL search_path = pg_catalog, public, pg_temp", []);
            await ExecuteAsync(_sql, transaction, """
                INSERT INTO documents (scope, root, body)
                SELECT $1, entry.root, entry.body::jsonb
                FROM unnest($2::text[], $3::text[]) AS entry(root, body)
                ON CONFLICT (scope, root) DO UPDATE SET body = EXCLUDED.body
                """, [scope, existingRoots, bodies]);
        }

        if (existingRoots.Length < roots.Length)
        {
            await ExecuteAsync(_sql, transaction, """
                DELETE FROM public.documents
                WHERE scope = $1 AND root=ANY($2) AND root <> ALL($3)
                """, [scope, roots, existingRoots]);
        }
    }

    private async Task<List<Load>> ReadLoadsAsync(NpgsqlTransaction transaction, string[] roots)
    {
        await using var command = CreateCommand(_sql, transaction,
            "SELECT id, reference FROM public.loads WHERE id=ANY($1)", [roots]);
        await using var reader = await command.ExecuteReaderAsync();
        var loads = new List<Load>();
        while (await reader.ReadAsync())
            loads.Add(new Load(reader.GetString(0), reader.GetString(1)));

        return loads;
    }

    private async Task<Dictionary<string, List<Item>>> ReadStopsAsync(
        NpgsqlTransaction transaction, string[] existingRoots)
    {
        var stops = existingRoots.ToDictionary(root => root, _ => new List<Item>(), StringComparer.Ordinal);
        await using var command = CreateCommand(_sql, transaction,
            "SELECT id, load_id, sequence FROM public.stops WHERE load_id=ANY($1) LIMIT $2",
            [existingRoots, SourceRowLimit + 1]);
        await using var reader = await command.ExecuteReaderAsync();
        var count = 0;
        while (await reader.ReadAsync())
        {
            if (++count > SourceRowLimit)
                throw new InvalidOperationException($"The page exceeds the source row limit of {SourceRowLimit} Stops.");

            stops[reader.GetString(1)].Add(new Item(reader.GetString(0), reader.GetInt32(2)));
        }

        return stops;
    }

    private async Task PublishAsync(Guid scope)
    {
        await using var transaction = await _sql.BeginTransactionAsync();
        await LockAsync(transaction, $"Search publication: {_name}");
        await ExecuteAsync(_sql, transaction,
            "DELETE FROM public.builds WHERE name = $1 AND last_root IS NULL", [_name]);
        await ExecuteAsync(_sql, transaction,
            "UPDATE public.builds SET last_root = NULL WHERE id = $1", [scope]);
        await transaction.CommitAsync();
    }

    private static Task LockAsync(NpgsqlTransaction transaction, string key) =>
        ExecuteAsync(transaction.Connection!, transaction,
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", [key]);

    private static async Task ExecuteAsync(NpgsqlConnection connection, NpgsqlTransaction? transaction,
        string statement, object[] values)
    {
        await using var command = CreateCommand(connection, transaction, statement, values);
        await command.ExecuteNonQueryAsync();
    }

    private static NpgsqlCommand CreateCommand(NpgsqlConnection connection, NpgsqlTransaction? transaction,
        string statement, object[] values)
    {
        var command = new NpgsqlCommand(statement, connection, transaction);
        foreach (var value in values)
            command.Parameters.Add(new NpgsqlParameter { Value = value });

        return command;
    }
}
