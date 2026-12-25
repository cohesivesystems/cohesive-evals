using Npgsql;
using System.Security.Claims;

namespace Fulfillment.Application;

internal static class PartnerOrders
{
    internal sealed record Incoming(string ExternalId, int Revision, string Sku, int Quantity);
    internal sealed record Receipt(string OrderId, string Partner, string ExternalId, int Revision);

    public static async Task Map(WebApplication app)
    {
        var database = app.Services.GetRequiredService<NpgsqlDataSource>();
        await using var schema = database.CreateCommand("""
            CREATE TABLE IF NOT EXISTS partner_orders(
                partner text COLLATE "C" NOT NULL, external_id text COLLATE "C" NOT NULL,
                revision integer NOT NULL, sku text NOT NULL, quantity integer NOT NULL,
                order_id text UNIQUE NOT NULL REFERENCES orders(id) DEFERRABLE INITIALLY DEFERRED,
                PRIMARY KEY(partner, external_id, revision));
            """);
        await schema.ExecuteNonQueryAsync();
        app.Use(async (http, next) =>
        {
            if (http.User.HasClaim("origin", "partner") && http.Request.Path != "/partner/submit-order")
                http.Response.StatusCode = 403;
            else
                await next(http);
        });
        app.MapPost("/partner/submit-order", Submit);
        app.MapGet("/orders/{id}/origin", Origin);
    }

    static async Task<IResult> Origin(string id, ClaimsPrincipal user, NpgsqlDataSource database, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        await using var read = database.CreateCommand(
            "SELECT partner,external_id,revision FROM partner_orders WHERE order_id=$1");
        read.Parameters.AddWithValue(id);
        await using var row = await read.ExecuteReaderAsync(ct);
        return await row.ReadAsync(ct)
            ? Results.Ok(new Receipt(id, row.GetString(0), row.GetString(1), row.GetInt32(2)))
            : Results.NotFound();
    }

    static async Task<IResult> Submit(Incoming input, HttpContext http, NpgsqlDataSource database, CancellationToken ct)
    {
        if (!http.User.HasClaim("origin", "partner")) return Results.StatusCode(403);
        if (input.Revision != 1 || input.Quantity <= 0 || string.IsNullOrWhiteSpace(input.ExternalId)
            || input.ExternalId.Length > 128 || string.IsNullOrWhiteSpace(input.Sku) || input.Sku.Length > 128
            || input.ExternalId.Contains('\0') || input.Sku.Contains('\0'))
            return Results.BadRequest();

        var partner = http.User.FindFirstValue(ClaimTypes.NameIdentifier)!;
        var id = Guid.NewGuid().ToString("D");
        await using var db = await database.OpenConnectionAsync(ct);
        await using var tx = await db.BeginTransactionAsync(ct);
        // Concurrent retries wait for the first publication. A rollback leaves the key free.
        await using var insert = new NpgsqlCommand("""
            INSERT INTO partner_orders(partner,external_id,revision,sku,quantity,order_id)
            VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (partner,external_id,revision) DO NOTHING
            """, db, tx);
        insert.Parameters.AddWithValue(partner);
        insert.Parameters.AddWithValue(input.ExternalId);
        insert.Parameters.AddWithValue(input.Revision);
        insert.Parameters.AddWithValue(input.Sku);
        insert.Parameters.AddWithValue(input.Quantity);
        insert.Parameters.AddWithValue(id);
        if (await insert.ExecuteNonQueryAsync(ct) == 0)
        {
            await using var lookup = new NpgsqlCommand("""
                SELECT order_id,sku,quantity FROM partner_orders WHERE partner=$1 AND external_id=$2 AND revision=$3
                """, db, tx);
            lookup.Parameters.AddWithValue(partner);
            lookup.Parameters.AddWithValue(input.ExternalId);
            lookup.Parameters.AddWithValue(input.Revision);
            await using var row = await lookup.ExecuteReaderAsync(ct);
            if (!await row.ReadAsync(ct)) throw new InvalidOperationException("Missing accepted order");
            if (row.GetString(1) != input.Sku || row.GetInt32(2) != input.Quantity) return Results.Conflict();
            return Results.Ok(new Receipt(row.GetString(0), partner, input.ExternalId, input.Revision));
        }

        InventoryItem stock;
        await using (var read = new NpgsqlCommand("SELECT available,max_per_order FROM inventory WHERE sku=$1 FOR UPDATE", db, tx))
        {
            read.Parameters.AddWithValue(input.Sku);
            await using var row = await read.ExecuteReaderAsync(ct);
            if (!await row.ReadAsync(ct)) return Results.Conflict();
            stock = new(input.Sku, row.GetInt32(0), row.GetInt32(1));
        }
        var (after, outcome) = InventoryRules.Reserve(stock, input.Quantity);
        if (outcome != StockOutcome.Reserved) return Results.Conflict();
        var order = new Order(id, OrderStatus.Draft, Remaining: input.Quantity).Apply(OrderCommand.Submit)
            ?? throw new InvalidOperationException("Cannot submit new order");

        await Activity.Identify(http, db, tx);
        await using var publish = new NpgsqlBatch(db, tx);
        var create = new NpgsqlBatchCommand("INSERT INTO orders(id,status,remaining) VALUES ($1,$2,$3)");
        create.Parameters.AddWithValue(id);
        create.Parameters.AddWithValue(order.Status.ToString());
        create.Parameters.AddWithValue(order.Remaining);
        publish.BatchCommands.Add(create);
        var reserve = new NpgsqlBatchCommand("INSERT INTO reservations(id,order_id,sku,quantity) VALUES ($1,$1,$2,$3)");
        reserve.Parameters.AddWithValue(id);
        reserve.Parameters.AddWithValue(input.Sku);
        reserve.Parameters.AddWithValue(input.Quantity);
        publish.BatchCommands.Add(reserve);
        var debit = new NpgsqlBatchCommand("UPDATE inventory SET available=$2 WHERE sku=$1");
        debit.Parameters.AddWithValue(input.Sku);
        debit.Parameters.AddWithValue(after.Available);
        publish.BatchCommands.Add(debit);
        await publish.ExecuteNonQueryAsync(ct);
        await tx.CommitAsync(ct);
        return Results.Ok(new Receipt(id, partner, input.ExternalId, input.Revision));
    }
}
