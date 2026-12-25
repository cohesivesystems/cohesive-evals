using System.Text.Json;
using Npgsql;

var builder = WebApplication.CreateBuilder();
builder.Logging.ClearProviders().AddConsole(o => o.LogToStandardErrorThreshold = LogLevel.Trace);
builder.Logging.SetMinimumLevel(LogLevel.Warning);
builder.WebHost.UseUrls("http://127.0.0.1:0");
var app = builder.Build();
var url = new Uri(Environment.GetEnvironmentVariable("CLUSTER_DATABASE_URL")!);
await using var db = NpgsqlDataSource.Create(new NpgsqlConnectionStringBuilder {
    Host = url.Host, Port = url.Port, Database = url.AbsolutePath[1..],
    Username = url.UserInfo.Split(':')[0], Password = url.UserInfo.Split(':')[1]
}.ConnectionString);
if (args[0] == "start")
{
    await using var create = db.CreateCommand("""
        CREATE TABLE orders(id text PRIMARY KEY, remaining int NOT NULL);
        CREATE TABLE shipments(seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            id text REFERENCES orders, key text, quantity int NOT NULL, UNIQUE(id,key));
        CREATE TABLE delivered(subscriber text, seq bigint REFERENCES shipments, PRIMARY KEY(subscriber,seq));
        """);
    await create.ExecuteNonQueryAsync();
}
if (Environment.GetEnvironmentVariable("EVENT_VERSION") == "2")
{
    await using var migrate = db.CreateCommand("""
        ALTER TABLE shipments ADD COLUMN IF NOT EXISTS unit text;
        ALTER TABLE shipments ALTER COLUMN unit SET DEFAULT 'each';
        """);
    await migrate.ExecuteNonQueryAsync();
}
var api = app.MapGroup("/orders");
api.MapPost("/{id}/pack", async (string id) =>
{
    await using var insert = db.CreateCommand("INSERT INTO orders VALUES ($1,3)");
    insert.Parameters.AddWithValue(id);
    await insert.ExecuteNonQueryAsync();
    return new { id };
});
api.MapGet("/{id}/shipping", async (string id) =>
{
    await using var read = db.CreateCommand("SELECT remaining FROM orders WHERE id=$1");
    read.Parameters.AddWithValue(id);
    var remaining = (int)(await read.ExecuteScalarAsync())!;
    return new { id, remaining, held = false, status = remaining == 0 ? "Shipped" : "Packed" };
});
api.MapGet("/{id}/history", async (string id) =>
{
    await using var read = db.CreateCommand("SELECT array_agg(quantity ORDER BY seq) FROM shipments WHERE id=$1");
    read.Parameters.AddWithValue(id);
    return new { quantities = await read.ExecuteScalarAsync() as int[] ?? [] };
});
api.MapPost("/{id}/ship", async (string id, Ship input, HttpContext http) =>
{
    await using var connection = await db.OpenConnectionAsync();
    await using var tx = await connection.BeginTransactionAsync();
    await using var read = new NpgsqlCommand("SELECT remaining FROM orders WHERE id=$1 FOR UPDATE", connection, tx);
    read.Parameters.AddWithValue(id);
    var remaining = (int)(await read.ExecuteScalarAsync())!;
    await using var prior = new NpgsqlCommand("SELECT quantity FROM shipments WHERE id=$1 AND key=$2", connection, tx);
    prior.Parameters.AddWithValue(id);
    prior.Parameters.AddWithValue(input.Key);
    var receipt = new { id, input.Key, input.Quantity };
    if (await prior.ExecuteScalarAsync() is int previous)
        return previous == input.Quantity ? Results.Ok(receipt) : Results.Conflict(new { code = "KeyReused" });
    if (input.Quantity <= 0 || input.Quantity > remaining) return Results.Conflict(new { code = "NotShippable" });
    await using var update = new NpgsqlCommand("UPDATE orders SET remaining=remaining-$2 WHERE id=$1", connection, tx);
    update.Parameters.AddWithValue(id);
    update.Parameters.AddWithValue(input.Quantity);
    await update.ExecuteNonQueryAsync();
    await using var append = new NpgsqlCommand("INSERT INTO shipments(id,key,quantity) VALUES ($1,$2,$3)", connection, tx);
    append.Parameters.AddWithValue(id);
    append.Parameters.AddWithValue(input.Key);
    append.Parameters.AddWithValue(input.Quantity);
    await append.ExecuteNonQueryAsync();
    await tx.CommitAsync();
    if (http.Request.Headers.ContainsKey("x-drop-response")) http.Abort();
    return Results.Ok(receipt);
});

await app.StartAsync();
Console.WriteLine(app.Urls.Single());
var subscribers = JsonSerializer.Deserialize<string[]>(Environment.GetEnvironmentVariable("SUBSCRIBERS")!)!;
using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(4) };
var receiver = Environment.GetEnvironmentVariable("RECEIVER");
var completed = await Task.WhenAny(subscribers.Select(Dispatch).Append(app.WaitForShutdownAsync()));
await completed;

async Task Dispatch(string subscriber)
{
    // One worker per subscriber. Only the oldest unacknowledged shipment per order is eligible.
    var unit = Environment.GetEnvironmentVariable("EVENT_VERSION") == "2" ? "unit" : "NULL::text";
    while (true)
    {
        var pending = new List<Shipment>();
        await using var read = db.CreateCommand($"""
            SELECT DISTINCT ON (id) seq,id,key,quantity,{unit} FROM shipments s
            WHERE NOT EXISTS (SELECT FROM delivered WHERE subscriber=$1 AND seq=s.seq)
            ORDER BY id,seq
            """);
        read.Parameters.AddWithValue(subscriber);
        await using (var rows = await read.ExecuteReaderAsync())
            while (await rows.ReadAsync())
                pending.Add(new(rows.GetInt64(0), rows.GetString(1), rows.GetString(2), rows.GetInt32(3),
                    rows.IsDBNull(4) ? null : rows.GetString(4)));
        await Task.WhenAll(pending.Select(async e =>
        {
            object body = subscriber == "analytics"
                ? new { e.Id, e.Key, e.Quantity, e.Unit } : new { e.Id, e.Key, e.Quantity };
            try
            {
                using var response = await client.PostAsJsonAsync($"{receiver}/{subscriber}", body);
                if (!response.IsSuccessStatusCode) return;
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException) { return; }
            await using var ack = db.CreateCommand("INSERT INTO delivered VALUES ($1,$2)");
            ack.Parameters.AddWithValue(subscriber);
            ack.Parameters.AddWithValue(e.Sequence);
            await ack.ExecuteNonQueryAsync();
        }));
        await Task.Delay(100);
    }
}

record Ship(string Key, int Quantity);
record Shipment(long Sequence, string Id, string Key, int Quantity, string? Unit);
