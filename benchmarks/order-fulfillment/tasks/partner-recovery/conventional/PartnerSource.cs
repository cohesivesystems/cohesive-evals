using System.Net.Http.Json;
using Npgsql;

namespace Fulfillment.Application;

internal sealed record OrderPage(PartnerOrders.Incoming[] Orders, string? NextCursor);

internal sealed class PartnerSource(HttpClient client, string path, string partner, PartnerOrders orders,
    NpgsqlDataSource database, bool archive)
{
    readonly string stream = archive ? "archive" : "live";
    string? cursor;
    bool loaded;
    bool complete;

    internal static async Task MigrateAsync(NpgsqlDataSource database)
    {
        await using var command = database.CreateCommand("""
            CREATE TABLE IF NOT EXISTS partner_progress (
                partner text NOT NULL, stream text NOT NULL, cursor_token text,
                complete boolean NOT NULL, PRIMARY KEY (partner, stream))
            """);
        await command.ExecuteNonQueryAsync();
    }

    async Task ResumeAsync(CancellationToken ct)
    {
        await using var read = database.CreateCommand("""
            SELECT cursor_token, complete FROM partner_progress WHERE partner=$1 AND stream=$2
            """);
        read.Parameters.AddWithValue(partner);
        read.Parameters.AddWithValue(stream);
        await using var row = await read.ExecuteReaderAsync(ct);
        if (await row.ReadAsync(ct))
        {
            cursor = row.IsDBNull(0) ? null : row.GetString(0);
            complete = row.GetBoolean(1);
        }
        loaded = true;
    }

    public async Task<int> PollAsync(CancellationToken ct)
    {
        if (!loaded) await ResumeAsync(ct);
        if (complete) return 0;
        var url = cursor is null ? path : path + "?cursor=" + Uri.EscapeDataString(cursor);
        var page = await client.GetFromJsonAsync<OrderPage>(url, ct)
            ?? throw new InvalidDataException("Missing partner page");
        var idle = page.Orders.Length == 0 && page.NextCursor == cursor;
        if (idle && !archive) return 0;
        if (!idle && (page.NextCursor is null || page.NextCursor == cursor))
            throw new InvalidDataException("Expected advancing partner cursor");
        foreach (var order in page.Orders)
            await orders.ApplyAsync(partner, order, ct);

        // One owner per feed. A crash before this statement replays committed records.
        await using var save = database.CreateCommand("""
            INSERT INTO partner_progress(partner, stream, cursor_token, complete) VALUES ($1,$2,$3,$4)
            ON CONFLICT (partner, stream) DO UPDATE
            SET cursor_token = excluded.cursor_token, complete = excluded.complete
            """);
        save.Parameters.AddWithValue(partner);
        save.Parameters.AddWithValue(stream);
        save.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Text, (object?)page.NextCursor ?? DBNull.Value);
        save.Parameters.AddWithValue(idle);
        await save.ExecuteNonQueryAsync(ct);
        cursor = page.NextCursor;
        complete = idle;
        return page.Orders.Length;
    }
}
