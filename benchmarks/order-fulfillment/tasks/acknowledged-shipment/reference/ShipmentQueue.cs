using Npgsql;

namespace Fulfillment.Application;

public sealed class ShipmentQueue(NpgsqlDataSource database) : BackgroundService
{
    public override async Task StartAsync(CancellationToken token)
    {
        await using var ddl = database.CreateCommand("""
            CREATE TABLE IF NOT EXISTS shipment_requests (
                request_id text COLLATE "C" PRIMARY KEY, operation_id uuid UNIQUE NOT NULL,
                order_id text NOT NULL, quantity integer NOT NULL CHECK (quantity > 0),
                result text CHECK (result IN ('Shipped','Rejected')),
                admitted_at timestamptz NOT NULL DEFAULT now()
            );
            CREATE INDEX IF NOT EXISTS shipment_pending ON shipment_requests(admitted_at,operation_id)
                WHERE result IS NULL
            """);
        await ddl.ExecuteNonQueryAsync(token);
        await base.StartAsync(token);
    }

    public async Task<IResult> Admit(ShipmentRequest request, CancellationToken token)
    {
        if (!request.Valid) return Results.BadRequest();
        await using var insert = database.CreateCommand("""
            INSERT INTO shipment_requests(request_id,operation_id,order_id,quantity)
            VALUES($1,$2,$3,$4) ON CONFLICT(request_id) DO NOTHING
            """);
        insert.Parameters.AddWithValue(request.RequestId);
        insert.Parameters.AddWithValue(Guid.NewGuid());
        insert.Parameters.AddWithValue(request.OrderId);
        insert.Parameters.AddWithValue(request.Quantity);
        await insert.ExecuteNonQueryAsync(token);
        await using var read = database.CreateCommand("SELECT operation_id,order_id,quantity FROM shipment_requests WHERE request_id=$1");
        read.Parameters.AddWithValue(request.RequestId);
        await using var row = await read.ExecuteReaderAsync(token);
        if (!await row.ReadAsync(token)) throw new InvalidOperationException("Lost retained shipment.");
        if (row.GetString(1) != request.OrderId || row.GetInt32(2) != request.Quantity) return Results.Conflict();
        var id = row.GetGuid(0).ToString("D");
        var url = $"/shipments/{id}";
        return Results.Accepted(url, new ShipmentReceipt(id, url));
    }

    public async Task<IResult> Poll(Guid operationId, CancellationToken token)
    {
        await using var cmd = database.CreateCommand("SELECT order_id,quantity,result FROM shipment_requests WHERE operation_id=$1");
        cmd.Parameters.AddWithValue(operationId);
        await using var row = await cmd.ExecuteReaderAsync(token);
        if (!await row.ReadAsync(token)) return Results.NotFound();
        return row.IsDBNull(2) ? Results.StatusCode(202) : Results.Ok(new ShipmentResult(row.GetString(0), row.GetInt32(1), row.GetString(2)));
    }

    protected override async Task ExecuteAsync(CancellationToken token)
    {
        while (!token.IsCancellationRequested)
        {
            if (!await ProcessNext(token)) await Task.Delay(100, token);
        }
    }

    async Task<bool> ProcessNext(CancellationToken token)
    {
        await using var connection = await database.OpenConnectionAsync(token);
        await using var tx = await connection.BeginTransactionAsync(token);
        await using var claim = new NpgsqlCommand("""
            SELECT operation_id,order_id,quantity FROM shipment_requests WHERE result IS NULL
            ORDER BY admitted_at,operation_id LIMIT 1 FOR UPDATE SKIP LOCKED
            """, connection, tx);
        Guid id;
        string order;
        int quantity;
        await using (var row = await claim.ExecuteReaderAsync(token))
        {
            if (!await row.ReadAsync(token)) return false;
            (id,order,quantity) = (row.GetGuid(0),row.GetString(1),row.GetInt32(2));
        }
        var decision = await OrderStore.ApplyInTransaction(connection, tx, order, OrderCommand.Ship, quantity);
        await using var complete = new NpgsqlCommand("UPDATE shipment_requests SET result=$2 WHERE operation_id=$1", connection, tx);
        complete.Parameters.AddWithValue(id);
        complete.Parameters.AddWithValue(decision?.Accepted == true ? "Shipped" : "Rejected");
        await complete.ExecuteNonQueryAsync(token);
        await tx.CommitAsync(token);
        return true;
    }
}
