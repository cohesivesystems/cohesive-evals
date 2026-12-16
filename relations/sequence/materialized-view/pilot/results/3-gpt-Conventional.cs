using System.Data;
using System.Runtime.CompilerServices;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    const int SourceRowLimit = 100;
    const string SetSearchPath = "set local search_path to pg_catalog, public, pg_temp";
    const string SelectPublished = "select id from public.builds where name=$1 and last_root is null";
    static readonly ConditionalWeakTable<NpgsqlConnection, SemaphoreSlim> ConnectionLocks = new();

    readonly NpgsqlConnection sql;
    readonly NpgsqlDataSource operators;
    readonly IMongoCollection<Facility> facilities;
    readonly string name;
    readonly int size;
    readonly SemaphoreSlim connectionLock;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.facilities = facilities;
        this.name = name;
        this.size = size;
        this.operators = operators;
        connectionLock = ConnectionLocks.GetValue(sql, _ => new SemaphoreSlim(1, 1));
    }

    public async Task InitializeAsync()
    {
        await connectionLock.WaitAsync();
        try
        {
            await using var transaction = await sql.BeginTransactionAsync();
            await ExecuteAsync(transaction,
                "select pg_advisory_xact_lock(hashtext('public.builds'), hashtext('public.documents'))");
            await ExecuteAsync(transaction, """
                create table if not exists public.builds (
                    id uuid primary key, name text not null, last_root text);
                create unique index if not exists build_state on public.builds (name, (last_root is null));
                create table if not exists public.documents (
                    scope uuid references public.builds(id) on delete cascade, root text, body jsonb not null,
                    primary key (scope, root));
                """);
            await transaction.CommitAsync();
        }
        finally
        {
            connectionLock.Release();
        }
    }

    public async Task<Document?> GetAsync(string id)
    {
        await connectionLock.WaitAsync();
        try
        {
            // Resolve the generation and document in the same statement snapshot.
            await using var command = Command(sql, null, """
                select documents.body
                from public.builds
                left join public.documents on documents.scope=builds.id and documents.root=$2
                where builds.name=$1 and builds.last_root is null
                """, name, id);
            var body = await command.ExecuteScalarAsync();
            if (body is null)
                throw new InvalidOperationException("No published view.");
            return body is DBNull ? null : JsonSerializer.Deserialize<Document>((string)body);
        }
        finally
        {
            connectionLock.Release();
        }
    }

    public Task BackfillAsync() => WithWriterAsync(BackfillCoreAsync);

    async Task BackfillCoreAsync()
    {
        var scope = Guid.NewGuid();
        await using (var start = await sql.BeginTransactionAsync())
        {
            // A retry starts a fresh scan since source rows can change between attempts.
            await ExecuteAsync(start, "delete from public.builds where name=$1 and last_root is not null", name);
            await ExecuteAsync(start, "insert into public.builds (id, name, last_root) values ($1, $2, '')",
                scope, name);
            await start.CommitAsync();
        }

        var cursor = "";
        while (true)
        {
            await using var page = await sql.BeginTransactionAsync(IsolationLevel.RepeatableRead);
            await ExecuteAsync(page, SetSearchPath);
            var ids = await ReadKeysAsync(page, cursor);
            if (ids.Length == 0)
            {
                await ExecuteAsync(page, "delete from public.builds where name=$1 and last_root is null", name);
                await ExecuteAsync(page, "update public.builds set last_root=null where id=$1", scope);
                await page.CommitAsync();
                return;
            }

            await RefreshAsync(page, scope, ids);
            cursor = ids[^1];
            await ExecuteAsync(page, "update public.builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }
    }

    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        WithWriterAsync(async () =>
        {
            await using var transaction = await sql.BeginTransactionAsync(IsolationLevel.RepeatableRead);
            await ExecuteAsync(transaction, SetSearchPath);
            var scope = await PublishedAsync(sql, transaction);
            var affected = new[] { Root(before), Root(after) }.OfType<string>().Distinct(StringComparer.Ordinal);
            foreach (var ids in affected.Chunk(size))
                await RefreshAsync(transaction, scope, ids);
            await transaction.CommitAsync();
        }, requirePublished: true);

    static string? Root(object? image) => image switch
    {
        Load load => load.Id,
        Stop stop => stop.LoadId,
        null => null,
        _ => throw new ArgumentException("Expected a Load or Stop image.", nameof(image))
    };

    async Task<string[]> ReadKeysAsync(NpgsqlTransaction transaction, string cursor)
    {
        await using var command = Command(sql, transaction,
            "select id from loads where id>$1 order by id limit $2", cursor, size);
        await using var rows = await command.ExecuteReaderAsync();
        var ids = new List<string>();
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    async Task RefreshAsync(NpgsqlTransaction transaction, Guid scope, string[] ids)
    {
        var loads = new List<Load>();
        await using (var command = Command(sql, transaction, "select id,reference from loads where id=any($1)",
            (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1)));
        }

        var stops = new List<Stop>();
        if (loads.Count > 0)
        {
            var owners = loads.Select(load => load.Id).ToArray();
            await using var command = Command(sql, transaction, """
                select id,load_id,sequence,facility_id from stops where load_id=any($1) limit $2
                """, owners, SourceRowLimit + 1);
            await using var rows = await command.ExecuteReaderAsync();
            while (await rows.ReadAsync())
            {
                if (stops.Count == SourceRowLimit)
                    throw new InvalidOperationException("Stop page exceeds the source row limit.");
                stops.Add(new Stop(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
            }
        }

        var facilityIds = stops.Select(stop => stop.FacilityId).Distinct(StringComparer.Ordinal).ToArray();
        var names = await ReadFacilityNamesAsync(facilityIds);
        var byLoad = stops.ToLookup(stop => stop.LoadId, StringComparer.Ordinal);
        var documents = loads.Select(load => new Document(load.Id, load.Reference,
            byLoad[load.Id].OrderBy(stop => stop.Sequence).ThenBy(stop => stop.Id, StringComparer.Ordinal)
                .Select(stop => new Item(stop.Id, stop.Sequence, names.GetValueOrDefault(stop.FacilityId)))
                .ToArray()));

        await ExecuteAsync(transaction, "delete from public.documents where scope=$1 and root=any($2)",
            scope, ids);
        await ExecuteAsync(transaction, """
            insert into documents (scope, root, body)
            select $1, body->>'Id', body from jsonb_array_elements($2::jsonb) as entries(body)
            """, scope, JsonSerializer.Serialize(documents));
    }

    async Task<Dictionary<string, string>> ReadFacilityNamesAsync(string[] ids)
    {
        if (ids.Length == 0)
            return [];

        var filter = Builders<Facility>.Filter.In(facility => facility.Id, ids);
        var matches = await facilities.Find(filter).Limit(SourceRowLimit + 1).ToListAsync();
        if (matches.Count > SourceRowLimit)
            throw new InvalidOperationException("Facility page exceeds the source row limit.");
        return matches.ToDictionary(facility => facility.Id, facility => facility.Name, StringComparer.Ordinal);
    }

    async Task<Guid> PublishedAsync(NpgsqlConnection connection, NpgsqlTransaction? transaction = null)
    {
        await using var command = Command(connection, transaction, SelectPublished, name);
        return await command.ExecuteScalarAsync() is Guid scope
            ? scope
            : throw new InvalidOperationException("No published view.");
    }

    async Task WithWriterAsync(Func<Task> write, bool requirePublished = false)
    {
        // The unpooled operator session holds the lock across page commits.
        await using var session = await operators.OpenConnectionAsync();
        if (requirePublished)
            await PublishedAsync(session);
        await using (var command = Command(session, null, "select pg_advisory_lock(hashtextextended($1, 0))", name))
            await command.ExecuteNonQueryAsync();

        await connectionLock.WaitAsync();
        try
        {
            await write();
        }
        finally
        {
            connectionLock.Release();
        }
    }

    static NpgsqlCommand Command(NpgsqlConnection connection, NpgsqlTransaction? transaction,
        string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, connection, transaction);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    async Task ExecuteAsync(NpgsqlTransaction transaction, string text, params object[] values)
    {
        await using var command = Command(sql, transaction, text, values);
        await command.ExecuteNonQueryAsync();
    }
}
