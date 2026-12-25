using Npgsql;

namespace Fulfillment.Application;

public sealed record ReviewItem(string Id, string LineId, string PreviousOrderId, string OrderId);
public delegate Task<ReviewItem[]> ReadReviews(CancellationToken ct);

public sealed class ReviewService(NpgsqlDataSource db, ILogger<ReviewService> log) : BackgroundService
{
    public static void Map(WebApplication app)
    {
        app.MapGet("/fulfillment-reviews", (ReadReviews read, CancellationToken ct) => read(ct));
        app.MapPost("/warehouse-consumers/reviews/replay", async (NpgsqlDataSource db, CancellationToken ct) =>
        {
            await using var cmd = db.CreateCommand("""
                INSERT INTO review_pending SELECT id FROM warehouse_moves ORDER BY id ON CONFLICT DO NOTHING
                """);
            await cmd.ExecuteNonQueryAsync(ct);
            return Results.StatusCode(202);
        });
        app.MapPost("/warehouse-consumers/{consumer}/{action}", async (string consumer, string action,
            NpgsqlDataSource db, CancellationToken ct) =>
        {
            var table = consumer switch { "reviews" => "review_control", "search" => "pick_publication", _ => null };
            if (table is null || action is not ("pause" or "resume")) return Results.NotFound();
            await using var cmd = db.CreateCommand($"UPDATE {table} SET paused=$1 WHERE singleton");
            cmd.Parameters.AddWithValue(action == "pause");
            return await cmd.ExecuteNonQueryAsync(ct) == 1 ? Results.Ok() : Results.Conflict();
        });
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try
            {
                await using var cmd = db.CreateCommand("""
                    WITH running AS MATERIALIZED (SELECT singleton FROM review_control WHERE NOT paused FOR UPDATE),
                    batch AS (SELECT id FROM review_pending,running ORDER BY id LIMIT 64),
                    claimed AS (DELETE FROM review_pending USING batch WHERE review_pending.id=batch.id RETURNING review_pending.id)
                    INSERT INTO warehouse_reviews SELECT id FROM claimed ON CONFLICT DO NOTHING
                    """);
                if (await cmd.ExecuteNonQueryAsync(ct) > 0) continue;
            }
            catch (NpgsqlException ex) when (!ct.IsCancellationRequested)
            {
                log.LogWarning(ex, "Review delivery rolled back and will retry");
            }
            await Task.Delay(75,ct);
        }
    }
}
