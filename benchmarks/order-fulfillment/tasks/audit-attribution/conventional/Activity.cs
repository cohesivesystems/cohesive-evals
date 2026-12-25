using System.Security.Claims;
using System.Text.Json;
using Npgsql;

namespace Fulfillment.Application;

internal static class Activity
{
    internal sealed record Attribution(string Actor, string Source, string Operation, Guid ChangeId);
    internal sealed record Entry(string Summary, Attribution? Attribution);

    // One trusted HTTP action per local unit of work. Unrelated background steps have no caller.
    internal static async Task Identify(HttpContext? http, NpgsqlConnection connection, NpgsqlTransaction tx)
    {
        if (http?.User.Identity?.IsAuthenticated != true) return;
        var route = (RouteEndpoint)http.GetEndpoint()!;
        var action = new Attribution(http.User.FindFirstValue(ClaimTypes.NameIdentifier)!,
            http.User.FindFirstValue("origin")!, route.RoutePattern.RawText!.Split('/')[^1], Guid.NewGuid());
        await using var command = new NpgsqlCommand("SELECT set_config('app.action', $1, true)", connection, tx);
        command.Parameters.AddWithValue(JsonSerializer.Serialize(action));
        await command.ExecuteNonQueryAsync(http.RequestAborted);
    }

    internal static Attribution? Read(NpgsqlDataReader row, int index) =>
        row.IsDBNull(index) ? null : JsonSerializer.Deserialize<Attribution>(row.GetString(index));

    internal static async Task<IResult> Stock(string sku, NpgsqlDataSource database, CancellationToken ct)
    {
        await using var query = database.CreateCommand("""
            SELECT h.before_units, h.after_units, h.attribution
            FROM inventory i LEFT JOIN stock_activity h ON h.sku = i.sku
            WHERE i.sku = $1 ORDER BY h.position
            """);
        query.Parameters.AddWithValue(sku);
        await using var rows = await query.ExecuteReaderAsync(ct);
        if (!await rows.ReadAsync(ct)) return Results.NotFound();
        var entries = new List<Entry>();
        do
        {
            if (!rows.IsDBNull(0))
                entries.Add(new($"Available {rows.GetInt32(0)} → {rows.GetInt32(1)}", Read(rows, 2)));
        } while (await rows.ReadAsync(ct));
        return Results.Ok(entries);
    }
}
