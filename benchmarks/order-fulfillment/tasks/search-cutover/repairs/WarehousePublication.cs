using Npgsql;

namespace Fulfillment.Application;

public sealed record WarehousePage(string Location, PickRow[] Items);
public delegate Task<PickRow[]> CurrentPage(string location, CancellationToken ct);

public sealed class WarehousePublication(NpgsqlDataSource db, CurrentPage current, SearchTarget target,
    ILogger<WarehousePublication> log) : BackgroundService
{
    volatile bool active;

    public static void Map(WebApplication app)
    {
        app.MapGet("/locations/{id}/pick-list", (string id, WarehousePublication publication, CancellationToken ct) =>
            publication.Page(id, ct));
        app.MapPost("/warehouse-publications", async (WarehousePublication publication, CancellationToken ct) =>
        {
            await publication.Begin(ct);
            return Results.StatusCode(202);
        });
        app.MapGet("/warehouse-publications", (WarehousePublication publication) =>
            Results.Ok(new { state = publication.active ? "Active" : "Building" }));
    }

    async Task<PickRow[]> Page(string id, CancellationToken ct) =>
        active ? (await target.Read(id, ct))?.Items ?? [] : await current(id, ct);

    async Task Begin(CancellationToken ct)
    {
        await using var command = db.CreateCommand("""
            WITH started AS (INSERT INTO pick_publication(singleton) VALUES(true)
                ON CONFLICT DO NOTHING RETURNING singleton)
            INSERT INTO pick_dirty SELECT DISTINCT location FROM picking_assignment,started
            ORDER BY location ON CONFLICT(location) DO UPDATE SET location=excluded.location
            """);
        await command.ExecuteNonQueryAsync(ct);
    }

    public override async Task StartAsync(CancellationToken ct)
    {
        await using var cmd = db.CreateCommand("SELECT active FROM pick_publication");
        active = await cmd.ExecuteScalarAsync(ct) is true;
        await base.StartAsync(ct);
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try
            {
                if (await Tick(ct)) continue;
            }
            catch (Exception ex) when (!ct.IsCancellationRequested)
            {
                // The failed transaction retains the location. Whole-document replacement can replay.
                log.LogWarning(ex, "Warehouse publication will retry");
            }
            await Task.Delay(100, ct);
        }
    }

    async Task<bool> Tick(CancellationToken ct)
    {
        await using var conn = await db.OpenConnectionAsync(ct);
        await using var tx = await conn.BeginTransactionAsync(ct);
        await using var control = new NpgsqlCommand("SELECT active FROM pick_publication FOR UPDATE",conn,tx);
        if (await control.ExecuteScalarAsync(ct) is not bool published) return false;
        await using var claim = new NpgsqlCommand("""
            DELETE FROM pick_dirty WHERE location=(SELECT location FROM pick_dirty ORDER BY location LIMIT 1 FOR UPDATE)
            RETURNING location
            """,conn,tx);
        if (await claim.ExecuteScalarAsync(ct) is string key)
        {
            if (!published) await target.Ensure(ct);
            await target.Write(key, await current(key,ct),ct);
            await tx.CommitAsync(ct);
            return true;
        }
        if (published) return false;
        // A writer must commit both the source change and its dirty marker before or after this cut.
        await using var fence = new NpgsqlCommand("LOCK TABLE pick_dirty IN SHARE MODE",conn,tx);
        await fence.ExecuteNonQueryAsync(ct);
        await using var pending = new NpgsqlCommand("SELECT EXISTS(SELECT FROM pick_dirty)",conn,tx);
        if (await pending.ExecuteScalarAsync(ct) is true) return true;
        await target.Ensure(ct);
        await target.Promote(ct);
        await using var mark = new NpgsqlCommand("UPDATE pick_publication SET active=true",conn,tx);
        await mark.ExecuteNonQueryAsync(ct);
        await tx.CommitAsync(ct);
        active = true;
        return true;
    }
}
