using System.Text.Json;
using System.Text.Json.Serialization;
using Npgsql;

namespace Fulfillment.Application;

public sealed record SourceLine(string Id, [property:JsonPropertyName("order_id")] string OrderId, string Sku, int Quantity);

public static class IndexDelivery
{
    public static async Task Apply(NpgsqlDataSource db, LineDelivery item, CancellationToken ct)
    {
        await using var connection = await db.OpenConnectionAsync(ct);
        await using var tx = await connection.BeginTransactionAsync(ct);
        await using var receipt = new NpgsqlCommand("INSERT INTO broker_index_receipts VALUES($1) ON CONFLICT DO NOTHING",connection,tx);
        receipt.Parameters.AddWithValue(item.EventId);
        if (await receipt.ExecuteNonQueryAsync(ct) == 1)
        {
            var next = item.CurrentLine?.Deserialize<SourceLine>(LineDelivery.Json);
            await LineReplica.Apply(tx, item, next, ct);
            await using var touch = new NpgsqlCommand("""
                INSERT INTO pick_dirty SELECT DISTINCT location FROM unnest($1::text[]) AS location
                ORDER BY location ON CONFLICT(location) DO UPDATE SET location=excluded.location
                """,connection,tx);
            touch.Parameters.AddWithValue(item.Locations);
            await touch.ExecuteNonQueryAsync(ct);
        }
        await tx.CommitAsync(ct);
    }
}
