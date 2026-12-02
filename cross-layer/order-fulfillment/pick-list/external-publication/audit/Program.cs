using System.Runtime.CompilerServices;
using System.Text.Json;
using Cohesive.Storage.Materialization;
using Fulfillment.Application;
using Npgsql;

// Run only against the dedicated seeded fixture supplied by verify.py.
await using var db = NpgsqlDataSource.Create(Environment.GetEnvironmentVariable("AUDIT_DATABASE")
    ?? throw new InvalidOperationException("Run through verify.py against a disposable fixture."));
var definition = Materialization.DefinePerInput(new("warehouse/pick-list"), PickList.ByLocation)
    .Route<LocationStock>((stock, _, _) => ValueTask.FromResult(stock.Location))
    .Route<ReservationLine>((line, side, ct) => LocateOrder(line.OrderId, side, ct));

var replacements = new Dictionary<string, Pick[]>();
var written = new List<string>();
var evidence = new Dictionary<string, Dictionary<string, Pick[]>>();
var publication = definition.Prepare(PickList.Prepare(db), Locations, (key, value, _) =>
{
    replacements[key] = value;
    written.Add(key);
    return Task.CompletedTask;
});

await publication.RebuildAsync();
Record("baseline");
var stock = new LocationStock("[\"L00\", \"shared\"]", "L00", "shared", 8, false);
var blocked = stock with { Quarantined = true };
await Change("UPDATE pick_stock SET quarantined=true WHERE location='L00' AND sku='shared'");
await publication.ApplyAsync(stock, blocked);
Record("quarantine");
await Change("UPDATE pick_stock SET quarantined=false WHERE location='L00' AND sku='shared'");
await publication.ApplyAsync(blocked, stock);
Record("release");

// Equal-priority candidates on both sides of the page boundary exercise order moves.
var order = new WarehouseOrder("O00089", "L00", 9, "Packed", false);
var moved = order with { Location = "L01" };
await Change("UPDATE pick_orders SET location='L01' WHERE id='O00089'");
await publication.ApplyAsync(order, moved);
Record("move-order");

// The parent rows are stable across this line change; both lookups see the correct image cut.
var line = new ReservationLine("O00099-0", "O00099", "S99", 1);
var reassigned = line with { OrderId = "O01099" };
await Change("UPDATE cohesive_reservations SET order_id='O01099' WHERE partition_key='local' AND reservation_id='O00099-0'");
await publication.ApplyAsync(line, reassigned);
Record("move-line");
await Change("UPDATE pick_stock SET quarantined=true WHERE location='controls' AND sku='ok'");
var control = new LocationStock("[\"controls\", \"ok\"]", "controls", "ok", 2, false);
await publication.ApplyAsync(control, control with { Quarantined = true });
Record("empty");
Console.WriteLine(JsonSerializer.Serialize(evidence, new JsonSerializerOptions(JsonSerializerDefaults.Web)));

void Record(string stage)
{
    // Duplicate replacements for the same key in a single change are a failed audit.
    evidence.Add(stage, written.ToDictionary(key => key, key => replacements[key]));
    written.Clear();
}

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

async Task Change(string sql)
{
    await using var command = db.CreateCommand(sql);
    if (await command.ExecuteNonQueryAsync() != 1)
        throw new InvalidOperationException("Audit mutation must affect exactly one source row.");
}
