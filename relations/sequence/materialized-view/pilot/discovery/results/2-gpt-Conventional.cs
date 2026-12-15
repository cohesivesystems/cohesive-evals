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

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities,
        string name, int size, NpgsqlDataSource operators)
    {
        this.sql = sql;
        this.facilities = facilities;
        this.name = name;
        this.size = size;
    }

    NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    async Task ExecuteAsync(string text, params object[] values)
    {
        await using var command = Command(text, values);
        await command.ExecuteNonQueryAsync();
    }

    public Task InitializeAsync() => ExecuteAsync("""
        CREATE TABLE IF NOT EXISTS public.builds (
            id uuid PRIMARY KEY,
            name text NOT NULL,
            last_root text);
        CREATE UNIQUE INDEX IF NOT EXISTS build_state ON public.builds (name, (last_root IS NULL));
        CREATE TABLE IF NOT EXISTS public.documents (
            scope uuid REFERENCES public.builds (id) ON DELETE CASCADE,
            root text,
            body jsonb NOT NULL,
            PRIMARY KEY (scope, root));
        """);

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            SELECT d.body
            FROM public.builds b
            LEFT JOIN public.documents d ON d.scope=b.id AND d.root=$2
            WHERE b.name=$1 AND b.last_root IS NULL
            """, name, id);
        var body = await command.ExecuteScalarAsync();
        return body switch
        {
            null => throw new InvalidOperationException("No published view."),
            string json => JsonSerializer.Deserialize<Document>(json),
            _ => null
        };
    }

    public async Task BackfillAsync()
    {
        // Keep backfills for this view serialized across page commits.
        var lockName = "Search.Backfill:" + name;
        await ExecuteAsync("SELECT pg_advisory_lock(hashtextextended($1, 0))", lockName);
        try
        {
            var scope = Guid.NewGuid();
            await using (var start = await sql.BeginTransactionAsync())
            {
                await ExecuteAsync("DELETE FROM public.builds WHERE name=$1 AND last_root IS NOT NULL", name);
                await ExecuteAsync("INSERT INTO public.builds (id, name, last_root) VALUES ($1, $2, '')", scope, name);
                await start.CommitAsync();
            }

            var cursor = "";
            while (true)
            {
                await using var page = await sql.BeginTransactionAsync();
                await ExecuteAsync("SET LOCAL search_path TO public, pg_temp");
                var ids = await LoadKeysAsync(cursor);
                if (ids.Length == 0)
                    break;

                await ReplaceAsync(scope, ids);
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
        finally
        {
            if (sql.State == ConnectionState.Open)
                await ExecuteAsync("SELECT pg_advisory_unlock(hashtextextended($1, 0))", lockName);
        }
    }

    async Task<string[]> LoadKeysAsync(string cursor)
    {
        await using var command = Command("SELECT id FROM loads WHERE id>$1 ORDER BY id LIMIT $2", cursor, size);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    async Task ReplaceAsync(Guid scope, string[] ids)
    {
        List<Load> loads = [];
        await using (var command = Command("SELECT id,reference FROM loads WHERE id=ANY($1)", (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add(new Load(rows.GetString(0), rows.GetString(1)));
        }

        List<Stop> stops = [];
        if (loads.Count > 0)
        {
            var owners = loads.Select(load => load.Id).ToArray();
            await using var command = Command("""
                SELECT id,load_id,sequence,facility_id FROM stops WHERE load_id=ANY($1)
                ORDER BY sequence,id LIMIT 101
                """, (object)owners);
            await using var rows = await command.ExecuteReaderAsync();
            while (await rows.ReadAsync())
            {
                if (stops.Count == SourceRowLimit)
                    throw new InvalidOperationException("Stop page exceeds the source row limit.");
                stops.Add(new Stop(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
            }
        }

        var names = await FacilityNamesAsync(stops);
        var stopsByLoad = stops.ToLookup(stop => stop.LoadId, StringComparer.Ordinal);
        var documents = loads.Select(load => new Document(load.Id, load.Reference,
            stopsByLoad[load.Id].Select(stop => new Item(stop.Id, stop.Sequence,
                names.GetValueOrDefault(stop.FacilityId))).ToArray())).ToArray();

        await ExecuteAsync("DELETE FROM documents WHERE scope=$1 AND root=ANY($2)", scope, ids);
        await ExecuteAsync("""
            INSERT INTO documents (scope, root, body)
            SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) AS doc
            """, scope, JsonSerializer.Serialize(documents));
    }

    async Task<Dictionary<string, string>> FacilityNamesAsync(List<Stop> stops)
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
