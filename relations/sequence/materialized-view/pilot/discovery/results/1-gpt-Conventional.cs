using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private const int StopRowLimit = 100;

    private readonly NpgsqlConnection _sql;
    private readonly NpgsqlDataSource _operators;
    private readonly string _name;
    private readonly int _size;
    private readonly SemaphoreSlim _backfillGate = new(1);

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

        // Serialize initialization even when both tables are still absent.
        await using (var schemaLock = new NpgsqlCommand(
            "SELECT pg_advisory_xact_lock(72634819, 1)", connection, transaction))
        {
            await schemaLock.ExecuteNonQueryAsync();
        }

        await using (var command = new NpgsqlCommand("""
            CREATE TABLE IF NOT EXISTS public.builds (
                id uuid PRIMARY KEY,
                name text NOT NULL,
                last_root text
            );
            CREATE UNIQUE INDEX IF NOT EXISTS builds_published_name_idx
                ON public.builds (name) WHERE last_root IS NULL;
            CREATE TABLE IF NOT EXISTS public.documents (
                scope uuid REFERENCES public.builds(id) ON DELETE CASCADE,
                root text,
                body jsonb NOT NULL,
                PRIMARY KEY (scope, root)
            );
            """, connection, transaction))
        {
            await command.ExecuteNonQueryAsync();
        }

        await transaction.CommitAsync();
    }

    public async Task BackfillAsync()
    {
        await _backfillGate.WaitAsync();
        try
        {
            var scope = Guid.NewGuid();
            await using (var create = new NpgsqlCommand(
                "INSERT INTO public.builds (id, name, last_root) VALUES ($1, $2, '')", _sql))
            {
                create.Parameters.Add(new NpgsqlParameter { Value = scope });
                create.Parameters.Add(new NpgsqlParameter { Value = _name });
                await create.ExecuteNonQueryAsync();
            }

            var cursor = string.Empty;
            while (true)
            {
                var keys = await ReadPageKeysAsync(cursor);
                if (keys.Length == 0)
                    break;

                await using (var page = await _sql.BeginTransactionAsync())
                {
                    await RefreshBatchAsync(scope, keys, page);

                    cursor = keys[^1];
                    await using var checkpoint = new NpgsqlCommand(
                        "UPDATE public.builds SET last_root = $2 WHERE id = $1", _sql, page);
                    checkpoint.Parameters.Add(new NpgsqlParameter { Value = scope });
                    checkpoint.Parameters.Add(new NpgsqlParameter { Value = cursor });
                    await checkpoint.ExecuteNonQueryAsync();
                    await page.CommitAsync();
                }

                if (keys.Length < _size)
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
        const string unpublished = "The search view has not been published.";
        await using var connection = await _operators.OpenConnectionAsync();
        await using var command = new NpgsqlCommand("""
            SELECT d.body::text
            FROM public.builds AS b
            LEFT JOIN public.documents AS d ON d.scope = b.id AND d.root = $2
            WHERE b.name = $1 AND b.last_root IS NULL
            """, connection);
        command.Parameters.Add(new NpgsqlParameter { Value = _name });
        command.Parameters.Add(new NpgsqlParameter { Value = id });

        object? body;
        try
        {
            body = await command.ExecuteScalarAsync();
        }
        catch (PostgresException exception) when (exception.SqlState == PostgresErrorCodes.UndefinedTable)
        {
            throw new InvalidOperationException(unpublished, exception);
        }

        if (body is null)
            throw new InvalidOperationException(unpublished);

        return body is DBNull ? null : JsonSerializer.Deserialize<Document>((string)body);
    }

    private async Task<string[]> ReadPageKeysAsync(string cursor)
    {
        await using var command = new NpgsqlCommand(
            "SELECT id FROM public.loads WHERE id > $1 ORDER BY id LIMIT $2", _sql);
        command.Parameters.Add(new NpgsqlParameter { Value = cursor });
        command.Parameters.Add(new NpgsqlParameter { Value = _size });

        var keys = new List<string>();
        await using var reader = await command.ExecuteReaderAsync();
        while (await reader.ReadAsync())
            keys.Add(reader.GetString(0));

        return keys.ToArray();
    }

    private async Task RefreshBatchAsync(Guid scope, string[] keys, NpgsqlTransaction transaction)
    {
        var loads = new Dictionary<string, (string? Reference, List<Item> Stops)>(StringComparer.Ordinal);
        await using (var command = new NpgsqlCommand(
            "SELECT id, reference FROM public.loads WHERE id=ANY($1)", _sql, transaction))
        {
            command.Parameters.Add(new NpgsqlParameter { Value = keys });
            await using var reader = await command.ExecuteReaderAsync();
            while (await reader.ReadAsync())
                loads.Add(reader.GetString(0), (reader.IsDBNull(1) ? null : reader.GetString(1), []));
        }

        if (loads.Count == 0)
            return;

        var roots = keys.Where(loads.ContainsKey).ToArray();
        await using (var command = new NpgsqlCommand(
            "SELECT id, load_id, sequence FROM public.stops WHERE load_id=ANY($1) LIMIT $2", _sql, transaction))
        {
            command.Parameters.Add(new NpgsqlParameter { Value = roots });
            command.Parameters.Add(new NpgsqlParameter { Value = StopRowLimit + 1 });
            await using var reader = await command.ExecuteReaderAsync();
            var count = 0;
            while (await reader.ReadAsync())
            {
                if (count == StopRowLimit)
                    throw new InvalidOperationException("The batch exceeded the source row limit for Stops.");

                loads[reader.GetString(1)].Stops.Add(new Item(reader.GetString(0), reader.GetInt32(2)));
                count++;
            }
        }

        var bodies = new string[roots.Length];
        for (var index = 0; index < roots.Length; index++)
        {
            var root = roots[index];
            var (reference, stops) = loads[root];
            stops.Sort(static (left, right) =>
            {
                var order = left.Sequence.CompareTo(right.Sequence);
                return order == 0 ? StringComparer.Ordinal.Compare(left.Id, right.Id) : order;
            });
            bodies[index] = JsonSerializer.Serialize(new Document(root, reference!, stops));
        }

        // Resolve the unqualified insert target within the page transaction.
        await using (var searchPath = new NpgsqlCommand(
            "SET LOCAL search_path TO pg_catalog, public, pg_temp", _sql, transaction))
        {
            await searchPath.ExecuteNonQueryAsync();
        }

        await using var insert = new NpgsqlCommand("""
            INSERT INTO documents (scope, root, body)
            SELECT $1, batch.root, batch.body::jsonb
            FROM unnest($2::text[], $3::text[]) AS batch(root, body)
            ON CONFLICT (scope, root) DO UPDATE SET body = EXCLUDED.body
            """, _sql, transaction);
        insert.Parameters.Add(new NpgsqlParameter { Value = scope });
        insert.Parameters.Add(new NpgsqlParameter { Value = roots });
        insert.Parameters.Add(new NpgsqlParameter { Value = bodies });
        await insert.ExecuteNonQueryAsync();
    }

    private async Task PublishAsync(Guid scope)
    {
        await using var transaction = await _sql.BeginTransactionAsync();
        await using (var publishLock = new NpgsqlCommand(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", _sql, transaction))
        {
            publishLock.Parameters.Add(new NpgsqlParameter { Value = _name });
            await publishLock.ExecuteNonQueryAsync();
        }

        await using (var remove = new NpgsqlCommand(
            "DELETE FROM public.builds WHERE name = $1 AND last_root IS NULL", _sql, transaction))
        {
            remove.Parameters.Add(new NpgsqlParameter { Value = _name });
            await remove.ExecuteNonQueryAsync();
        }

        await using (var publish = new NpgsqlCommand(
            "UPDATE public.builds SET last_root = NULL WHERE id = $1", _sql, transaction))
        {
            publish.Parameters.Add(new NpgsqlParameter { Value = scope });
            await publish.ExecuteNonQueryAsync();
        }

        await transaction.CommitAsync();
    }
}
