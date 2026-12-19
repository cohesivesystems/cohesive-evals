using Cohesive.Storage;
using Npgsql;

namespace Fulfillment.Application;

internal static class Enrollment
{
    // Read the public timeline while writers are drained. An opening has no shipment date.
    internal static async Task Import(NpgsqlDataSource db, IEntityAuditReader audit, DateOnly day)
    {
        var scope = FulfillmentStoragePolicy.LocalPartition;
        await using var list = db.CreateCommand("SELECT order_id FROM cohesive_orders WHERE partition_key = $1");
        list.Parameters.AddWithValue(scope);
        await using var orders = await list.ExecuteReaderAsync();
        await using var connection = await db.OpenConnectionAsync();
        await using var tx = await connection.BeginTransactionAsync();
        while (await orders.ReadAsync())
        {
            var id = orders.GetString(0);
            var timeline = await audit.ReadAsync(scope, id)
                ?? throw new InvalidOperationException("Missing order history.");
            foreach (var change in timeline.Changes)
            {
                if (!change.Fields.TryGetValue("remaining", out var balance)
                    || change.Fields.ContainsKey("cancelled")) continue;
                int after = balance.After.GetInt32();
                int units = balance.Before.GetInt32() - after;
                if (units <= 0) continue;
                await using var insert = new NpgsqlCommand(
                    "INSERT INTO shipment VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING", connection, tx);
                insert.Parameters.AddWithValue(id);
                insert.Parameters.AddWithValue(after);
                insert.Parameters.AddWithValue(day);
                insert.Parameters.AddWithValue(units);
                await insert.ExecuteNonQueryAsync();
            }
        }
        await tx.CommitAsync();
    }
}
