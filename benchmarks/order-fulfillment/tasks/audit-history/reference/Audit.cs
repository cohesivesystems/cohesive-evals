using Npgsql;

namespace Fulfillment.Application;

internal static class Audit
{
    internal static async Task<IResult> History(string id, NpgsqlDataSource database, CancellationToken ct)
    {
        await using var query = database.CreateCommand("""
            SELECT status, held, remaining, released, cancelled
            FROM order_history WHERE order_id = $1 ORDER BY position
            """);
        query.Parameters.AddWithValue(id);
        await using var rows = await query.ExecuteReaderAsync(ct);
        if (!await rows.ReadAsync(ct)) return Results.NotFound();

        var opening = Read(rows);
        var previous = opening;
        var changes = new List<Change>();
        while (await rows.ReadAsync(ct))
        {
            var current = Read(rows);
            changes.Add(Describe(previous, current));
            previous = current;
        }
        return Results.Ok(new { id, opening, changes });
    }

    sealed record Snapshot(string Status, bool Held, int Remaining, int Released, int Cancelled);
    sealed record Delta(object Before, object After);
    sealed record Change(string Summary, Dictionary<string, Delta> Fields);

    static Snapshot Read(NpgsqlDataReader row) =>
        new(row.GetString(0), row.GetBoolean(1), row.GetInt32(2), row.GetInt32(3), row.GetInt32(4));

    static Change Describe(Snapshot old, Snapshot next)
    {
        var fields = new Dictionary<string, Delta>();
        var labels = new List<string>();
        void Compare(string field, string label, object before, object after)
        {
            if (Equals(before, after)) return;
            fields.Add(field, new Delta(before, after));
            labels.Add($"{label} {Display(before)} → {Display(after)}");
        }

        Compare("status", "Status", old.Status, next.Status);
        Compare("held", "Held", old.Held, next.Held);
        Compare("remaining", "Remaining", old.Remaining, next.Remaining);
        Compare("released", "Released allowance", old.Released, next.Released);
        Compare("cancelled", "Cancelled units", old.Cancelled, next.Cancelled);
        return new(string.Join(" · ", labels), fields);
    }

    static string Display(object value) => value is bool flag
        ? (flag ? "true" : "false")
        : Convert.ToString(value, System.Globalization.CultureInfo.InvariantCulture)!;
}
