using System.Text.Json;
using Fulfillment.Application;
using Npgsql;

// Run only against the dedicated seeded fixture supplied by verify.py.
await using var db = NpgsqlDataSource.Create(Environment.GetEnvironmentVariable("AUDIT_DATABASE")
    ?? throw new InvalidOperationException("Run through verify.py against a disposable fixture."));
var replacements = new Dictionary<string, Pick[]>();
var written = new List<string>();
var evidence = new Dictionary<string, Dictionary<string, Pick[]>>();
var publication = PickListPublication.Prepare(db, (key, value, _) =>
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

async Task Change(string sql)
{
    await using var command = db.CreateCommand(sql);
    if (await command.ExecuteNonQueryAsync() != 1)
        throw new InvalidOperationException("Audit mutation must affect exactly one source row.");
}
