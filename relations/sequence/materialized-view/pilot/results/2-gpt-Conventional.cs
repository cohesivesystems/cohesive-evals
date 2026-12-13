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
        create table if not exists public.builds(
            id uuid primary key, name text not null, last_root text);
        create unique index if not exists build_state on public.builds(name,(last_root is null));
        create table if not exists public.documents(
            scope uuid references public.builds(id) on delete cascade, root text, body jsonb not null,
            primary key(scope,root));
        """);

    public async Task<Document?> GetAsync(string id)
    {
        await using var command = Command("""
            select d.body from public.builds b
            left join public.documents d on d.scope=b.id and d.root=$2
            where b.name=$1 and b.last_root is null
            """, name, id);
        return await command.ExecuteScalarAsync() switch
        {
            null => throw new InvalidOperationException("No published view."),
            DBNull => null,
            string json => JsonSerializer.Deserialize<Document>(json),
            _ => throw new InvalidOperationException("Unexpected document storage type.")
        };
    }

    async Task<string[]> ReadKeysAsync(string cursor)
    {
        await using var command = Command("select id from loads where id>$1 order by id limit $2", cursor, size);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    async Task<Guid> StartBuildAsync()
    {
        // A new scan may see different source data from a failed attempt.
        await using var transaction = await sql.BeginTransactionAsync();
        await ExecuteAsync("delete from public.builds where name=$1 and last_root is not null", name);
        var scope = Guid.NewGuid();
        await ExecuteAsync("insert into public.builds(id,name,last_root) values($1,$2,'')", scope, name);
        await transaction.CommitAsync();
        return scope;
    }

    public async Task BackfillAsync()
    {
        // The unpooled session holds the view lock across page commits.
        await using var operatorSession = await operators.OpenConnectionAsync();
        await using (var command = new NpgsqlCommand("select pg_advisory_lock(hashtextextended($1, 0))", operatorSession))
        {
            command.Parameters.AddWithValue("load search:" + name);
            await command.ExecuteNonQueryAsync();
        }

        var scope = await StartBuildAsync();
        var cursor = "";
        while (true)
        {
            await using var page = await sql.BeginTransactionAsync();
            await ExecuteAsync("set local search_path to pg_catalog, public, pg_temp");
            var ids = await ReadKeysAsync(cursor);
            if (ids.Length == 0)
                break;

            await ReplaceAsync(scope, ids);
            cursor = ids[^1];
            await ExecuteAsync("update public.builds set last_root=$1 where id=$2", cursor, scope);
            await page.CommitAsync();
        }

        await using var publish = await sql.BeginTransactionAsync();
        await ExecuteAsync("delete from public.builds where name=$1 and last_root is null", name);
        await ExecuteAsync("update public.builds set last_root=null where id=$1", scope);
        await publish.CommitAsync();
    }

    async Task ReplaceAsync(Guid scope, string[] ids)
    {
        const string roots = "select id,reference from loads where id=any($1)";
        List<Load> loads = [];
        await using (var command = Command(roots, (object)ids))
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
                loads.Add(new(rows.GetString(0), rows.GetString(1)));
        }

        List<Stop> stops = [];
        if (loads.Count > 0)
        {
            await using var command = Command($"""
                select id,load_id,sequence,facility_id from stops where load_id=any($1)
                order by sequence,id limit {SourceRowLimit + 1}
                """, (object)loads.Select(load => load.Id).ToArray());
            await using var rows = await command.ExecuteReaderAsync();
            while (await rows.ReadAsync())
            {
                if (stops.Count == SourceRowLimit)
                    throw new InvalidOperationException("Stop page exceeds the source row limit.");
                stops.Add(new(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3)));
            }
        }

        var facilityNames = await ReadFacilityNamesAsync(stops);
        var byLoad = stops.ToLookup(s => s.LoadId);
        var documents = loads.Select(load => new Document(load.Id, load.Reference,
            byLoad[load.Id].Select(stop => new Item(stop.Id, stop.Sequence,
                facilityNames.GetValueOrDefault(stop.FacilityId))).ToArray()));

        await ExecuteAsync("delete from documents where scope=$1 and root=any($2)", scope, ids);
        await ExecuteAsync("""
            INSERT INTO documents (scope, root, body)
            select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) as page(doc)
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
