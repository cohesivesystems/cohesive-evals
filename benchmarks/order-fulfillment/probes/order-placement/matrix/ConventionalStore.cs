using Npgsql;

sealed class ConventionalStore(NpgsqlDataSource db) : IStore
{
    public async Task<Stock?> ReadStock(string sku)
    {
        await using var cmd = db.CreateCommand("SELECT available, revision FROM stock WHERE tenant='local' AND id=$1");
        cmd.Parameters.AddWithValue(sku);
        await using var rows = await cmd.ExecuteReaderAsync();
        return await rows.ReadAsync() ? new(sku, "local", rows.GetInt32(0), rows.GetInt32(1)) : null;
    }

    public async Task<Order?> ReadOrder(string id)
    {
        await using var cmd = db.CreateCommand("SELECT sku, quantity, status FROM orders WHERE tenant='local' AND id=$1");
        cmd.Parameters.AddWithValue(id);
        await using var rows = await cmd.ExecuteReaderAsync();
        return await rows.ReadAsync() ? new(id, "local", rows.GetString(0), rows.GetInt32(1), rows.GetString(2)) : null;
    }

    public async Task<Outcome> Commit(Request input)
    {
        await using var connection = await db.OpenConnectionAsync();
        await using var tx = await connection.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        var outcome = await Decide();
        if (outcome == Outcome.Conflict) await tx.RollbackAsync();
        else await tx.CommitAsync();
        return outcome;

        async Task<Outcome> Decide()
        {
            int available, revision;
            await using (var stock = new NpgsqlCommand(
                "SELECT available, revision FROM stock WHERE tenant='local' AND id=$1 FOR UPDATE", connection, tx))
            {
                stock.Parameters.AddWithValue(input.Sku);
                await using var rows = await stock.ExecuteReaderAsync();
                if (!await rows.ReadAsync()) return Outcome.Missing;
                available = rows.GetInt32(0);
                revision = rows.GetInt32(1);
            }
            await using (var prior = new NpgsqlCommand(
                "SELECT sku, quantity FROM orders WHERE tenant='local' AND id=$1 FOR UPDATE", connection, tx))
            {
                prior.Parameters.AddWithValue(input.Id);
                await using var rows = await prior.ExecuteReaderAsync();
                if (await rows.ReadAsync())
                    return rows.GetString(0) == input.Sku && rows.GetInt32(1) == input.Quantity
                        ? Outcome.Replay : Outcome.Conflict;
            }
            if (input.Quantity <= 0 || available < input.Quantity) return Outcome.Rejected;
            if (revision != input.Expected) return Outcome.Stale;

            await using var update = new NpgsqlCommand("""
                UPDATE stock SET available=available-$2, revision=revision+1, observation_version=observation_version+1
                WHERE tenant='local' AND id=$1 AND revision=$3 AND available >= $2
                """, connection, tx);
            update.Parameters.AddWithValue(input.Sku);
            update.Parameters.AddWithValue(input.Quantity);
            update.Parameters.AddWithValue(input.Expected);
            if (await update.ExecuteNonQueryAsync() != 1) return Outcome.Stale;
            if (!await Insert("INSERT INTO orders VALUES ($1,'local',$2,$3,'Submitted',0) ON CONFLICT DO NOTHING") ||
                !await Insert("INSERT INTO reservations VALUES ($1,'local',$2,$3,0) ON CONFLICT DO NOTHING") ||
                !await Insert("INSERT INTO outbox VALUES ($1,'local',$2,$3,'OrderPlaced',0) ON CONFLICT DO NOTHING"))
                return Outcome.Conflict;
            return Outcome.Placed;
        }

        async Task<bool> Insert(string sql)
        {
            await using var cmd = new NpgsqlCommand(sql, connection, tx);
            cmd.Parameters.AddWithValue(input.Id);
            cmd.Parameters.AddWithValue(input.Sku);
            cmd.Parameters.AddWithValue(input.Quantity);
            return await cmd.ExecuteNonQueryAsync() == 1;
        }
    }
}
