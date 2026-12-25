using System.Text.Json;
using System.Text.Json.Serialization;
using Npgsql;

var json = new JsonSerializerOptions(JsonSerializerDefaults.Web)
{
    DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull
};
await using var sql = new NpgsqlConnection(Environment.GetEnvironmentVariable("LOAD_DB"));
await sql.OpenAsync();
await new NpgsqlCommand("create table if not exists snapshot(id int primary key, body jsonb)", sql)
    .ExecuteNonQueryAsync();
var saved = await new NpgsqlCommand("select body::text from snapshot where id=1", sql).ExecuteScalarAsync();
var app = saved is string body ? JsonSerializer.Deserialize<Application>(body, json)! : new Application();
Console.WriteLine("ready");
while (Console.ReadLine() is { } line)
{
    var request = JsonSerializer.Deserialize<Request>(line, json)!;
    if (request.Op == "Observe")
    {
        Console.WriteLine(JsonSerializer.Serialize(app.Observe(), json));
        continue;
    }
    if (request.Op == "Reset") app = new();
    var reply = request.Op == "Reset" ? new Reply("OK") : app.Handle(request);
    await using var save = new NpgsqlCommand("""
        insert into snapshot values(1,$1::jsonb)
        on conflict (id) do update set body=excluded.body
        """, sql);
    save.Parameters.AddWithValue(JsonSerializer.Serialize(app, json));
    await save.ExecuteNonQueryAsync();
    Console.WriteLine(JsonSerializer.Serialize(reply, json));
}

record Request(string Op, string Id = "", string Load = "", int Units = 0, int Start = 0,
    int End = 0, string Vehicle = "", string Driver = "", bool Enabled = false);
record Reply(string Result, int? Revision = null);
record Entry(string Load, int Revision, string Id, string Op, int Units);
record Row(string Load, int Start, int End, int Units, int Delivered, string Status,
    int Revision, string? Vehicle = null, string? Driver = null)
{
    public int Remaining => Units - Delivered;
}
