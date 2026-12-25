using Npgsql;

namespace Fulfillment.Application;

internal static class ShippingRead
{
    public static async Task<IResult> FromStream(NpgsqlDataSource database, string id, CancellationToken ct)
    {
        await using var command = database.CreateCommand("""
            SELECT state->>'status', (state->>'shipping_hold')::boolean,
                   (state->>'remaining')::integer, (state->>'released')::integer
            FROM order_head($1) WHERE state IS NOT NULL
            """);
        command.Parameters.AddWithValue(id);
        try
        {
            await using var row = await command.ExecuteReaderAsync(ct);
            if (!await row.ReadAsync(ct)) return Results.NotFound();
            return Results.Ok(new ShippingState(id, row.GetString(0), row.GetBoolean(1),
                row.GetInt32(2), row.GetInt32(3)));
        }
        catch (PostgresException error) when (error.SqlState == PostgresErrorCodes.RaiseException)
        {
            return Results.StatusCode(StatusCodes.Status503ServiceUnavailable);
        }
    }
}
