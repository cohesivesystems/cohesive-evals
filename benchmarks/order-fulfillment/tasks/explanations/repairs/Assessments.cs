using System.Data;
using System.Text.Json;
using Npgsql;

namespace Fulfillment.Application;

internal delegate Task<bool> OnPickingPage(string site, string orderId, NpgsqlTransaction tx, CancellationToken ct);
internal sealed record ItemEvidence(string Sku, long Required, long Available);
internal sealed record Assessment(string AssessmentId, string OrderId, string Warehouse, string Reason, int Priority,
    string Status, int Remaining, bool Held, int Released, ItemEvidence[] Items);
internal sealed record Ticket(string Location, int Priority, string Status, int Remaining, bool Held, int Released);

internal sealed class Assessments(NpgsqlDataSource db, OnPickingPage onPage)
{
    public static async Task Map(WebApplication app)
    {
        await using var init = app.Services.GetRequiredService<NpgsqlDataSource>().CreateCommand("""
            CREATE TABLE IF NOT EXISTS picking_assessment(id text PRIMARY KEY, evidence jsonb NOT NULL)
            """);
        await init.ExecuteNonQueryAsync();
        app.MapPut("/orders/{id}/picking-assessments/{key}", (string id, string key, Assessments store, CancellationToken ct) =>
            store.Capture(id, key, ct));
        app.MapGet("/picking-assessments/{key}", async (string key, Assessments store, CancellationToken ct) =>
            await store.Find(key, ct) is { } existing ? Results.Ok(existing) : Results.NotFound());
    }

    async Task<Assessment?> Find(string key, CancellationToken ct)
    {
        await using var read = db.CreateCommand("SELECT evidence::text FROM picking_assessment WHERE id=$1");
        read.Parameters.AddWithValue(key);
        return await read.ExecuteScalarAsync(ct) is string json ? JsonSerializer.Deserialize<Assessment>(json) : null;
    }

    public async Task<IResult> Capture(string id, string key, CancellationToken ct)
    {
        while (true)
        {
            if (await Find(key, ct) is { } prior)
                return prior.OrderId == id ? Results.Ok(prior) : Results.Conflict();
            await using var conn = await db.OpenConnectionAsync(ct);
            await using var tx = await conn.BeginTransactionAsync(IsolationLevel.RepeatableRead, ct);
            var ticket = await ReadTicket(id, tx, ct);
            if (ticket is null) return Results.NotFound();
            var items = await ReadItems(id, ticket.Location, tx, ct);
            var reason = ticket.Status != "Packed" || ticket.Remaining <= 0 ? "NotPacked"
                : ticket.Held && ticket.Released < ticket.Remaining ? "Held"
                : items.Sum(i => i.Required) != ticket.Remaining ? "IncompleteTicket"
                : items.Any(i => i.Available < i.Required) ? "StockShortage"
                : await onPage(ticket.Location, id, tx, ct) ? "Offered" : "BelowCutoff";
            var result = new Assessment(key,id,ticket.Location,reason,ticket.Priority,ticket.Status,
                ticket.Remaining,ticket.Held,ticket.Released,items);
            try
            {
                await using var insert = new NpgsqlCommand("INSERT INTO picking_assessment VALUES($1,$2::jsonb)",conn,tx);
                insert.Parameters.AddWithValue(key);
                insert.Parameters.AddWithValue(JsonSerializer.Serialize(result));
                await insert.ExecuteNonQueryAsync(ct);
                await tx.CommitAsync(ct);
                return Results.Json(result, statusCode: StatusCodes.Status201Created);
            }
            catch (PostgresException ex) when (ex.SqlState == PostgresErrorCodes.UniqueViolation)
            {
                // A concurrent creator owns this immutable key. Read its committed decision on the next iteration.
            }
        }
    }

    static async Task<Ticket?> ReadTicket(string id, NpgsqlTransaction tx, CancellationToken ct)
    {
        await using var command = new NpgsqlCommand(TicketSql.ById, tx.Connection, tx);
        command.Parameters.AddWithValue(id);
        await using var reader = await command.ExecuteReaderAsync(ct);
        return await reader.ReadAsync(ct) ? new(reader.GetString(0),reader.GetInt32(1),reader.GetString(2),
            reader.GetInt32(3),reader.GetBoolean(4),reader.GetInt32(5)) : null;
    }

    static async Task<ItemEvidence[]> ReadItems(string id, string site, NpgsqlTransaction tx, CancellationToken ct)
    {
        await using var command = new NpgsqlCommand("""
            SELECT l.sku, SUM(l.quantity)::bigint, COALESCE(s.units,0)::bigint
            FROM picking_line l LEFT JOIN picking_stock s ON s.sku=l.sku AND s.location=$2
            WHERE l.order_id=$1 GROUP BY l.sku,s.units
            """,tx.Connection,tx);
        command.Parameters.AddWithValue(id);
        command.Parameters.AddWithValue(site);
        await using var reader = await command.ExecuteReaderAsync(ct);
        var items = new List<ItemEvidence>();
        while (await reader.ReadAsync(ct)) items.Add(new(reader.GetString(0),reader.GetInt64(1),reader.GetInt64(2)));
        return items.OrderBy(item => item.Sku,StringComparer.Ordinal).ToArray();
    }
}
