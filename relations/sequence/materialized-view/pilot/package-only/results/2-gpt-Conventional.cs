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

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.facilities = facilities;
        this.name = name;
        this.size = size;
        this.operators = operators;
    }

    NpgsqlCommand Command(NpgsqlTransaction? transaction, string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql, transaction);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    async Task ExecuteAsync(NpgsqlTransaction transaction, string text, params object[] values)
    {
        await using var command = Command(transaction, text, values);
        await command.ExecuteNonQueryAsync();
    }

    public async Task InitializeAsync()
    {
        await using var transaction = await sql.BeginTransactionAsync();
        await ExecuteAsync(transaction, "select pg_advisory_xact_lock(hashtextextended('load search storage', 0))");
        await ExecuteAsync(transaction, """
            create table if not exists public.builds(
                id uuid primary key, name text not null, last_root text);
            create unique index if not exists build_state on public.builds(name, (last_root is null));
            create table if not exists public.documents(
                scope uuid references public.builds(id) on delete cascade, root text, body jsonb not null,
                primary key(scope, root));
            """);
        await transaction.CommitAsync();
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command(null, """
            select d.body
            from public.builds b
            left join public.documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        object? body;
        try
        {
            body = await command.ExecuteScalarAsync();
        }
        catch (PostgresException exception) when (exception.SqlState == PostgresErrorCodes.UndefinedTable)
        {
            throw new InvalidOperationException("No published view.", exception);
        }

        if (body is null)
            throw new InvalidOperationException("No published view.");
        return body is DBNull ? null : JsonSerializer.Deserialize<Document>((string)body);
    }

    public async Task BackfillAsync()
    {
        // Closing this unpooled connection releases the lock even when a page fails.
        await using var operation = await operators.OpenConnectionAsync();
        await using (var acquire = new NpgsqlCommand(
            "select pg_advisory_lock(hashtextextended('load search backfill:' || $1, 0))", operation))
        {
            acquire.Parameters.AddWithValue(name);
            await acquire.ExecuteNonQueryAsync();
        }

        var scope = Guid.NewGuid();
        await using (var start = await sql.BeginTransactionAsync())
        {
            await ExecuteAsync(start, "delete from public.builds where name=$1 and last_root is not null", name);
            await ExecuteAsync(start, "insert into public.builds (id, name, last_root) values ($1, $2, '')", scope, name);
            await start.CommitAsync();
        }

        var cursor = "";
        while (true)
        {
            await using var page = await sql.BeginTransactionAsync();
            await ExecuteAsync(page, "set local search_path = public, pg_temp");
            var ids = await ReadKeysAsync(page, cursor);
            if (ids.Length == 0)
                break;

            await RefreshBatchAsync(page, scope, ids);
            cursor = ids[^1];
            await ExecuteAsync(page, "update public.builds set last_root=$2 where id=$1", scope, cursor);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await ExecuteAsync(publish, "delete from public.builds where name=$1 and last_root is null", name);
        await ExecuteAsync(publish, "update public.builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    async Task<string[]> ReadKeysAsync(NpgsqlTransaction transaction, string cursor)
    {
        await using var command = Command(transaction, "select id from loads where id>$1 order by id limit $2", cursor, size);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    async Task RefreshBatchAsync(NpgsqlTransaction transaction, Guid scope, string[] ids)
    {
        List<Load> loads = [];
        await using (var query = Command(transaction, "select id,reference from loads where id=any($1)", (object)ids))
        await using (var rows = await query.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1)));
        }

        List<Stop> stops = [];
        if (loads.Count > 0)
        {
            var owners = loads.Select(load => load.Id).ToArray();
            await using var query = Command(transaction, $"""
                select id,load_id,sequence,facility_id from stops where load_id=any($1)
                limit {SourceRowLimit + 1}
                """, (object)owners);
            await using var rows = await query.ExecuteReaderAsync();
            while (await rows.ReadAsync())
            {
                if (stops.Count == SourceRowLimit)
                    throw new InvalidOperationException("Stop page exceeds the source row limit.");
                stops.Add(new Stop(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
            }
        }

        var facilityNames = await ReadFacilityNamesAsync(stops);
        var stopsByLoad = stops.ToLookup(stop => stop.LoadId, StringComparer.Ordinal);
        var documents = loads.Select(load => new Document(load.Id, load.Reference,
            stopsByLoad[load.Id]
                .OrderBy(stop => stop.Sequence)
                .ThenBy(stop => stop.Id, StringComparer.Ordinal)
                .Select(stop => new Item(stop.Id, stop.Sequence, facilityNames.GetValueOrDefault(stop.FacilityId)))
                .ToArray()));

        await ExecuteAsync(transaction, "delete from documents where scope=$1 and root=any($2)", scope, ids);
        await ExecuteAsync(transaction, """
            INSERT INTO documents (scope, root, body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc
            """, scope, JsonSerializer.Serialize(documents));
    }

    async Task<Dictionary<string, string>> ReadFacilityNamesAsync(List<Stop> stops)
    {
        if (stops.Count == 0)
            return new(StringComparer.Ordinal);

        var ids = stops.Select(stop => stop.FacilityId).Distinct(StringComparer.Ordinal).ToArray();
        var filter = Builders<Facility>.Filter.In(facility => facility.Id, ids);
        var matches = await facilities.Find(filter).Limit(SourceRowLimit + 1).ToListAsync();
        if (matches.Count > SourceRowLimit)
            throw new InvalidOperationException("Facility page exceeds the source row limit.");
        return matches.ToDictionary(facility => facility.Id, facility => facility.Name, StringComparer.Ordinal);
    }
}
