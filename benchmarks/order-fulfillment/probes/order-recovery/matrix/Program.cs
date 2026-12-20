using System.Diagnostics;
using System.Text.Json;

if (args[0] == "worker")
{
    try
    {
        await Worker.Run(args[1], args[2], args[3], long.Parse(args[4]), int.Parse(args[5]), int.Parse(args[6]));
    }
    catch (InvalidDataException error)
    {
        Console.WriteLine(JsonSerializer.Serialize(new { failure = error.Message }));
        Environment.ExitCode = 2;
    }
    return;
}
var host = args[0];
int trial = int.Parse(args[1]);
int count = int.Parse(args[4]);
var builder = WebApplication.CreateSlimBuilder();
builder.Logging.ClearProviders();
await using var app = builder.Build();
Dictionary<string, string> keys = [];
HashSet<string> effects = [];
Dictionary<string, List<string>> history = [];
const int delayMs = 10;
app.MapMethods("/{order}/{action}", ["GET", "POST"], async (string order, string action, HttpRequest request) =>
{
    await Task.Delay(delayMs);
    string key = request.Headers["Idempotency-Key"].ToString();
    string id = $"{order}/{action}";
    lock (keys)
    {
        if (key.Length == 0 || (keys.TryGetValue(id, out var prior) && prior != key))
            return Results.BadRequest();
        bool first = keys.TryAdd(id, key);
        if (!history.TryGetValue(order, out var calls)) history[order] = calls = [];
        if (request.Method == "GET")
        {
            calls.Add(effects.Contains(id) ? "found-" + action : "absent-" + action);
            return effects.Contains(id) ? Results.Text(id) : Results.NotFound();
        }
        calls.Add(action);
        if (first && action == "authorize" && order.StartsWith("retry-"))
            return Results.StatusCode(504);
        if (effects.Add(id)) calls.Add("applied-" + action);
        if (first && action == "authorize" && order.StartsWith("lost-"))
            return Results.StatusCode(504);
        return Results.Text(id);
    }
});
app.Urls.Add("http://127.0.0.1:0");
await app.StartAsync();
long accepted = DateTimeOffset.UtcNow.Ticks;
async Task<string> Launch(string mode)
{
    var info = new ProcessStartInfo("dotnet") { RedirectStandardOutput = true };
    foreach (var arg in new[] { typeof(Shipping).Assembly.Location, "worker", host, app.Urls.Single(),
        mode, accepted.ToString(), trial.ToString(), count.ToString() })
        info.ArgumentList.Add(arg);
    using var child = Process.Start(info)!;
    string data = await child.StandardOutput.ReadToEndAsync();
    await child.WaitForExitAsync();
    if (child.ExitCode == 2)
    {
        Console.WriteLine(data);
        Environment.Exit(0);
    }
    if (child.ExitCode != (mode == "crash" ? 77 : 0))
        throw new InvalidDataException($"{mode} worker exited with {child.ExitCode}");
    return data;
}
await Launch("crash");
await Task.Delay(TimeSpan.FromSeconds(4));
var restart = JsonSerializer.Deserialize<JsonElement>(await Launch("resume"));
var batches = JsonSerializer.Deserialize<JsonElement>(await Launch("measure"));
await app.StopAsync();
Console.WriteLine(JsonSerializer.Serialize(new
{
    trial, count, delayMs, frequency = Stopwatch.Frequency, strategies = new[] { "postgres", "memory" },
    restart, batches, history, effects = effects.Count
}));
