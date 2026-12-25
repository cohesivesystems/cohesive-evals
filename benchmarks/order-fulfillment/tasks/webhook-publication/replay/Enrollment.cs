using Npgsql;

namespace Fulfillment.Application;

public sealed partial record Subscriber
{
    // Provision before the host starts. The pin and any new work commit together.
    public static async Task Enroll(NpgsqlDataSource database, Subscriber[] subscribers,
        Func<Subscriber, NpgsqlConnection, NpgsqlTransaction, Task> initialize)
    {
        var requested = subscribers.Where(s => s.ReplayAfter != null || s.HistoryAfter != null).ToArray();
        if (requested.Length == 0) return;
        await using var connection = await database.OpenConnectionAsync();
        await using var tx = await connection.BeginTransactionAsync();
        await using var create = new NpgsqlCommand("""
            CREATE TABLE IF NOT EXISTS webhook_enrollment(customer text PRIMARY KEY, anchor text NOT NULL)
            """, connection, tx);
        await create.ExecuteNonQueryAsync();
        foreach (var s in requested)
        {
            if (string.IsNullOrWhiteSpace(s.ReplayAfter) || s.ReplayAfter != s.HistoryAfter ||
                !s.Accepts("shipment") || s.Accepts("draft-cancelled"))
                throw new InvalidOperationException("Replay requires a matching shipment-only grant.");
            await using var pin = new NpgsqlCommand("""
                INSERT INTO webhook_enrollment VALUES ($1,$2) ON CONFLICT DO NOTHING
                """, connection, tx);
            pin.Parameters.AddWithValue(s.Id);
            pin.Parameters.AddWithValue(s.ReplayAfter);
            if (await pin.ExecuteNonQueryAsync() == 1)
                await initialize(s, connection, tx);
            else
            {
                await using var find = new NpgsqlCommand(
                    "SELECT anchor FROM webhook_enrollment WHERE customer=$1", connection, tx);
                find.Parameters.AddWithValue(s.Id);
                if (await find.ExecuteScalarAsync() as string != s.ReplayAfter)
                    throw new InvalidOperationException("Cannot move an existing replay boundary.");
            }
        }
        await tx.CommitAsync();
    }
}
