using System.Globalization;
using Npgsql;

namespace Fulfillment.Application;

public static class ReviewReader
{
    public static ReadReviews Prepare(NpgsqlDataSource db) => async ct =>
    {
        await using var cmd = db.CreateCommand("""
            SELECT id,line_id,previous_order_id,order_id FROM warehouse_reviews JOIN warehouse_moves USING(id)
            ORDER BY id
            """);
        await using var rows = await cmd.ExecuteReaderAsync(ct);
        var items = new List<ReviewItem>();
        while (await rows.ReadAsync(ct))
            items.Add(new(rows.GetInt64(0).ToString(CultureInfo.InvariantCulture),rows.GetString(1),
                rows.GetString(2),rows.GetString(3)));
        return items.ToArray();
    };
}
