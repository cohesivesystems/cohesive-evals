using Npgsql;

namespace Fulfillment.Application;

public static class Quantities
{
    public sealed record Change(long? Milli);

    public static void MapQuantities(this WebApplication app)
    {
        Map("/v2/picking-lines/{id}", "picking_line", "quantity", "id=@id", 1);
        Map("/v2/picking-stock/{id}/{sku}", "picking_stock", "units", "location=@id AND sku=@sku", 0);

        void Map(string route, string table, string column, string key, long minimum)
        {
            app.MapGet(route, (HttpContext context, NpgsqlDataSource db) => Run(context, db, null));
            app.MapPut(route, (HttpContext context, NpgsqlDataSource db, Change change) =>
                Run(context, db, change));

            async Task<IResult> Run(HttpContext context, NpgsqlDataSource db, Change? change)
            {
                if (change != null && (change.Milli is null or > 2147483647000L || change.Milli < minimum))
                    return Results.BadRequest();
                var query = change == null
                    ? $"SELECT coalesce({column}_milli,{column}::bigint*1000) FROM {table} WHERE {key}"
                    : $"UPDATE {table} SET {column}_milli=@milli WHERE {key} RETURNING {column}_milli";
                await using var cmd = db.CreateCommand(query);
                cmd.Parameters.AddWithValue("id", (string)context.Request.RouteValues["id"]!);
                if (context.Request.RouteValues["sku"] is string sku) cmd.Parameters.AddWithValue("sku", sku);
                if (change?.Milli is long value) cmd.Parameters.AddWithValue("milli", value);
                return await cmd.ExecuteScalarAsync(context.RequestAborted) is long milli
                    ? Results.Ok(new { milli }) : Results.NotFound();
            }
        }
    }
}
