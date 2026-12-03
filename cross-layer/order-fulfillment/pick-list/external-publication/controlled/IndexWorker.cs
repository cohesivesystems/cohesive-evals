using Elastic.Clients.Elasticsearch;
using Elastic.Clients.Elasticsearch.IndexManagement;
using Npgsql;

// The two query implementations run under the same scheduling policy and resource budget.
internal sealed class IndexWorker(NpgsqlDataSource db, ElasticsearchClient elastic, string alias,
    Func<string, PageStore, CancellationToken, Task> publish) : BackgroundService
{
    string Index(int generation) => $"{alias}-g{generation}";

    public async Task Initialize(CancellationToken ct)
    {
        await using var cmd = db.CreateCommand(await File.ReadAllTextAsync(
            Path.Combine(AppContext.BaseDirectory, "state.sql"), ct));
        await cmd.ExecuteNonQueryAsync(ct);
        // The initial snapshot is populated before the first start. Never roll an existing alias back.
        var exists = await elastic.Indices.ExistsAliasAsync(alias, ct);
        if (!exists.Exists)
        {
            if (exists.ApiCallDetails.HttpStatusCode != 404) throw new IOException(exists.DebugInformation);
            await Promote(null, 1, ct);
        }
    }

    public async Task<IResult> Begin(int rate, CancellationToken ct)
    {
        if (rate is < 1 or > 1000) return Results.BadRequest();
        await using var conn = await db.OpenConnectionAsync(ct);
        await using var tx = await conn.BeginTransactionAsync(ct);
        await using var begin = new NpgsqlCommand("""
            UPDATE pick_sync SET building=active+1, completed=0, pages_per_second=$1, next_page='-infinity'
            WHERE building IS NULL
            """, conn, tx);
        begin.Parameters.AddWithValue(rate);
        if (await begin.ExecuteNonQueryAsync(ct) == 0) return Results.Conflict();
        await using var keys = new NpgsqlCommand(
            "INSERT INTO pick_backfill SELECT DISTINCT location FROM pick_orders", conn, tx);
        await keys.ExecuteNonQueryAsync(ct);
        await tx.CommitAsync(ct);
        return Results.Accepted();
    }

    public async Task<IResult> SetRate(int rate, CancellationToken ct)
    {
        if (rate is < 0 or > 1000) return Results.BadRequest();
        await using var cmd = db.CreateCommand("""
            UPDATE pick_sync SET pages_per_second=$1, next_page='-infinity' WHERE building IS NOT NULL
            """);
        cmd.Parameters.AddWithValue(rate);
        return await cmd.ExecuteNonQueryAsync(ct) == 1 ? Results.NoContent() : Results.Conflict();
    }

    public async Task<IResult> Status(CancellationToken ct)
    {
        await using var cmd = db.CreateCommand("SELECT active,building,completed,pages_per_second FROM pick_sync");
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        await reader.ReadAsync(ct);
        return Results.Ok(new
        {
            active = reader.GetInt32(0),
            building = reader.IsDBNull(1) ? (int?)null : reader.GetInt32(1),
            completed = reader.GetInt32(2),
            pagesPerSecond = reader.GetInt32(3)
        });
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            if (!await Tick(ct)) await Task.Delay(10, ct);
        }
    }

    async Task<bool> Tick(CancellationToken ct)
    {
        await using var conn = await db.OpenConnectionAsync(ct);
        await using var tx = await conn.BeginTransactionAsync(ct);
        // One transaction serializes page replacement, pause acknowledgments and alias promotion.
        await using var state = new NpgsqlCommand("""
            SELECT active,building,pages_per_second,next_page <= clock_timestamp() FROM pick_sync FOR UPDATE
            """, conn, tx);
        int active, rate;
        int? building;
        bool due;
        await using (var reader = await state.ExecuteReaderAsync(ct))
        {
            await reader.ReadAsync(ct);
            active = reader.GetInt32(0);
            building = reader.IsDBNull(1) ? null : reader.GetInt32(1);
            rate = reader.GetInt32(2);
            due = reader.GetBoolean(3);
        }
        await using var dirty = new NpgsqlCommand("""
            DELETE FROM pick_dirty WHERE location=(SELECT location FROM pick_dirty ORDER BY touched_at,location
                LIMIT 1 FOR UPDATE) RETURNING location
            """, conn, tx);
        var liveKey = await dirty.ExecuteScalarAsync(ct) as string;
        if (liveKey != null)
        {
            await Replace(active, liveKey, ct);
            if (building is int shadow) await Replace(shadow, liveKey, ct);
        }
        bool worked = liveKey != null;
        if (building is int candidate && rate > 0 && due)
        {
            await using var take = new NpgsqlCommand("""
                DELETE FROM pick_backfill WHERE location=(SELECT location FROM pick_backfill ORDER BY location LIMIT 1)
                RETURNING location
                """, conn, tx);
            if (await take.ExecuteScalarAsync(ct) is string key)
            {
                await Replace(candidate, key, ct);
                await using var advance = new NpgsqlCommand("""
                    UPDATE pick_sync SET completed=completed+1,
                        next_page=clock_timestamp()+interval '1 second'/pages_per_second
                    """, conn, tx);
                await advance.ExecuteNonQueryAsync(ct);
            }
            else if (liveKey == null)
            {
                // Fence watched source writers at the cut. A racing commit leaves a dirty key for the next tick.
                await using var fence = new NpgsqlCommand("LOCK TABLE pick_stock, reservations IN SHARE MODE", conn, tx);
                await fence.ExecuteNonQueryAsync(ct);
                await using var pending = new NpgsqlCommand("SELECT EXISTS(SELECT FROM pick_dirty)", conn, tx);
                if (await pending.ExecuteScalarAsync(ct) is false)
                {
                    await Promote(active, candidate, ct);
                    await using var done = new NpgsqlCommand("""
                        UPDATE pick_sync SET active=building, building=NULL, pages_per_second=0
                        """, conn, tx);
                    await done.ExecuteNonQueryAsync(ct);
                }
            }
            worked = true;
        }
        await tx.CommitAsync(ct);
        return worked;
    }

    Task Replace(int generation, string key, CancellationToken ct) =>
        publish(key, new PageStore(elastic, Index(generation)), ct);

    async Task Promote(int? previous, int candidate, CancellationToken ct)
    {
        var result = previous is int old
            ? await elastic.Indices.UpdateAliasesAsync(u => u.Actions(
                a => a.Remove(r => r.Index(Index(old)).Alias(alias).MustExist(false)),
                a => a.Add(r => r.Index(Index(candidate)).Alias(alias))), ct)
            : await elastic.Indices.UpdateAliasesAsync(u => u.Actions(
                a => a.Add(r => r.Index(Index(candidate)).Alias(alias))), ct);
        if (!result.IsValidResponse) throw new IOException(result.DebugInformation);
    }
}
