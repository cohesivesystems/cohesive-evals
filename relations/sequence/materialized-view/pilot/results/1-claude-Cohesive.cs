using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    private const int StopRowLimit = 100;
    private readonly NpgsqlConnection _sql;
    private readonly string _name;
    private readonly int _size;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        ArgumentOutOfRangeException.ThrowIfLessThanOrEqual(size, 0);
        _sql = sql;
        _name = name;
        _size = size;
    }

    private async Task<NpgsqlCommand> Cmd(string text, NpgsqlTransaction? tx = null)
    {
        await Task.CompletedTask;
        return new NpgsqlCommand(text, _sql, tx);
    }

    public async Task InitializeAsync()
    {
        await using var tx = await _sql.BeginTransactionAsync();
        await using (var c = await Cmd("SELECT pg_advisory_xact_lock(hashtext('cohesive_search_init'))", tx))
            await c.ExecuteNonQueryAsync();
        await using (var c = await Cmd(@"
CREATE TABLE IF NOT EXISTS public.search_views(
  view_name text COLLATE ""C"" PRIMARY KEY,
  generation bigint NOT NULL);
CREATE TABLE IF NOT EXISTS public.search_documents(
  view_name text COLLATE ""C"" NOT NULL,
  generation bigint NOT NULL,
  id text COLLATE ""C"" NOT NULL,
  document text NOT NULL,
  PRIMARY KEY(view_name, generation, id));", tx))
            await c.ExecuteNonQueryAsync();
        await tx.CommitAsync();
    }

    public async Task BackfillAsync()
    {
        long gen;
        await using (var tx = await _sql.BeginTransactionAsync())
        {
            await using var c = await Cmd(@"
SELECT COALESCE(GREATEST((SELECT generation FROM public.search_views WHERE view_name=@v),
                         (SELECT max(generation) FROM public.search_documents WHERE view_name=@v)),0)+1", tx);
            c.Parameters.AddWithValue("v", _name);
            gen = Convert.ToInt64(await c.ExecuteScalarAsync());
            await tx.CommitAsync();
        }

        var last = (string?)null;
        while (true)
        {
            await using var tx = await _sql.BeginTransactionAsync();
            var loads = new List<(string Id, string Reference)>();
            await using (var c = await Cmd(@"SELECT id, reference FROM public.loads
WHERE (@last::text IS NULL OR id > @last COLLATE ""C"") ORDER BY id COLLATE ""C"" LIMIT @n", tx))
            {
                c.Parameters.AddWithValue("last", NpgsqlTypes.NpgsqlDbType.Text, (object?)last ?? DBNull.Value);
                c.Parameters.AddWithValue("n", _size);
                await using var r = await c.ExecuteReaderAsync();
                while (await r.ReadAsync())
                    loads.Add((r.GetString(0), r.IsDBNull(1) ? "" : r.GetString(1)));
            }
            if (loads.Count == 0) { await tx.RollbackAsync(); break; }

            var ids = loads.Select(l => l.Id).ToArray();
            var stops = new Dictionary<string, List<Item>>();
            await using (var c = await Cmd(@"SELECT id, load_id, sequence FROM public.stops
WHERE load_id = ANY(@ids) ORDER BY load_id COLLATE ""C"", sequence, id COLLATE ""C"" LIMIT @n", tx))
            {
                c.Parameters.AddWithValue("ids", NpgsqlTypes.NpgsqlDbType.Array | NpgsqlTypes.NpgsqlDbType.Text, ids);
                c.Parameters.AddWithValue("n", StopRowLimit + 1);
                await using var r = await c.ExecuteReaderAsync();
                var count = 0;
                while (await r.ReadAsync())
                {
                    if (++count > StopRowLimit)
                        throw new InvalidOperationException("source row limit exceeded");
                    var owner = r.GetString(1);
                    if (!stops.TryGetValue(owner, out var list)) stops[owner] = list = new();
                    list.Add(new Item(r.GetString(0), r.GetInt32(2)));
                }
            }

            foreach (var (id, reference) in loads)
            {
                var doc = new Document(id, reference, stops.TryGetValue(id, out var s) ? s : new List<Item>());
                await using var c = await Cmd(@"INSERT INTO public.search_documents(view_name, generation, id, document)
VALUES(@v,@g,@i,@d)", tx);
                c.Parameters.AddWithValue("v", _name);
                c.Parameters.AddWithValue("g", gen);
                c.Parameters.AddWithValue("i", id);
                c.Parameters.AddWithValue("d", JsonSerializer.Serialize(doc));
                await c.ExecuteNonQueryAsync();
            }
            await tx.CommitAsync();
            last = loads[^1].Id;
            if (loads.Count < _size) break;
        }

        await using (var tx = await _sql.BeginTransactionAsync())
        {
            await using (var c = await Cmd(@"INSERT INTO public.search_views(view_name, generation) VALUES(@v,@g)
ON CONFLICT (view_name) DO UPDATE SET generation = EXCLUDED.generation", tx))
            {
                c.Parameters.AddWithValue("v", _name);
                c.Parameters.AddWithValue("g", gen);
                await c.ExecuteNonQueryAsync();
            }
            await using (var c = await Cmd("DELETE FROM public.search_documents WHERE view_name=@v AND generation<>@g", tx))
            {
                c.Parameters.AddWithValue("v", _name);
                c.Parameters.AddWithValue("g", gen);
                await c.ExecuteNonQueryAsync();
            }
            await tx.CommitAsync();
        }
    }

    public async Task<Document?> GetAsync(string id)
    {
        await using var tx = await _sql.BeginTransactionAsync();
        long? gen;
        await using (var c = await Cmd("SELECT generation FROM public.search_views WHERE view_name=@v", tx))
        {
            c.Parameters.AddWithValue("v", _name);
            gen = (long?)await c.ExecuteScalarAsync();
        }
        if (gen is null) throw new InvalidOperationException("View has not been published");
        await using var d = await Cmd("SELECT document FROM public.search_documents WHERE view_name=@v AND generation=@g AND id=@i", tx);
        d.Parameters.AddWithValue("v", _name);
        d.Parameters.AddWithValue("g", gen.Value);
        d.Parameters.AddWithValue("i", id);
        var json = (string?)await d.ExecuteScalarAsync();
        await tx.CommitAsync();
        return json is null ? null : JsonSerializer.Deserialize<Document>(json);
    }
}
