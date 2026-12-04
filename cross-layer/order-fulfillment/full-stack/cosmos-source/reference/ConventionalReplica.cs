using Npgsql;
namespace Fulfillment.Application;

public static class LineReplica
{
    public static async Task Apply(NpgsqlTransaction tx, LineDelivery item, SourceLine? line, CancellationToken ct)
    {
        await using var cmd = new NpgsqlCommand(line is null ? "DELETE FROM picking_line WHERE id=$1" : """
            INSERT INTO picking_line(id,order_id,sku,quantity) VALUES($1,$2,$3,$4)
            ON CONFLICT(id) DO UPDATE SET order_id=excluded.order_id,sku=excluded.sku,quantity=excluded.quantity
            """,tx.Connection,tx);
        cmd.Parameters.AddWithValue(item.Key);
        if (line is not null)
        {
            cmd.Parameters.AddWithValue(line.OrderId);
            cmd.Parameters.AddWithValue(line.Sku);
            cmd.Parameters.AddWithValue(line.Quantity);
        }
        await cmd.ExecuteNonQueryAsync(ct);
    }
}
