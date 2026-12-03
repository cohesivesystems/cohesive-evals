using System.Runtime.CompilerServices;
using Cohesive.Storage.Materialization;
using Fulfillment.Application;
using Npgsql;

internal static class PickListPublication
{
    public static PreparedPerInputMaterialization<string, Pick[]> Prepare(NpgsqlDataSource db,
        Func<string, Pick[], CancellationToken, Task> replace)
    {
        var definition = Materialization.DefinePerInput(new("warehouse/pick-list"), PickList.ByLocation)
            .Route<LocationStock>((stock, _, _) => ValueTask.FromResult(stock.Location))
            .Route<ReservationLine>((line, side, ct) => LocateOrder(line.OrderId, side, ct));
        return definition.Prepare(PickList.Prepare(db), Locations, replace);

        async IAsyncEnumerable<string> Locations([EnumeratorCancellation] CancellationToken ct)
        {
            await using var command = db.CreateCommand("SELECT DISTINCT location FROM pick_orders ORDER BY location");
            await using var reader = await command.ExecuteReaderAsync(ct);
            while (await reader.ReadAsync(ct)) yield return reader.GetString(0);
        }

        async ValueTask<string> LocateOrder(string id, MaterializationImageSide side, CancellationToken ct)
        {
            await using var command = db.CreateCommand("SELECT location FROM pick_orders WHERE id=$1");
            command.Parameters.AddWithValue(id);
            return await command.ExecuteScalarAsync(ct) as string
                ?? throw new InvalidOperationException($"Missing {side} parent location for {id}.");
        }
    }
}
