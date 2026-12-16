using Npgsql;

internal sealed class ReservationReplica
{
    public async Task ApplyAsync(NpgsqlTransaction tx, LineChange change)
    {
        await using var role = new NpgsqlCommand("SET LOCAL session_replication_role=replica", tx.Connection, tx);
        await role.ExecuteNonQueryAsync();
        if (change.After is { } line)
        {
            await using var write = new NpgsqlCommand("""
                INSERT INTO reservations(id,order_id,sku,quantity) VALUES($1,$2,$3,$4)
                ON CONFLICT (id) DO UPDATE SET order_id=EXCLUDED.order_id,sku=EXCLUDED.sku,quantity=EXCLUDED.quantity
                """, tx.Connection, tx);
            write.Parameters.AddWithValue(line.Id);
            write.Parameters.AddWithValue(line.OrderId);
            write.Parameters.AddWithValue(line.Sku);
            write.Parameters.AddWithValue(line.Quantity);
            await write.ExecuteNonQueryAsync();
        }
        else
        {
            await using var delete = new NpgsqlCommand("DELETE FROM reservations WHERE id=$1", tx.Connection, tx);
            delete.Parameters.AddWithValue(change.DeletedId);
            await delete.ExecuteNonQueryAsync();
        }
    }
}
