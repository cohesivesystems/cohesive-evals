using System.Diagnostics;
using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Cohesive.Prelude;
using Npgsql;

if (args[0] == "worker")
{
    try
    {
        await Worker.Run(args[1], args[2], args[3], args[4], long.Parse(args[5]));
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
string[] schedule = ["early", "lost", "refused", "queued", "crash-revoke", "crash-release"];
var ledgers = schedule.ToDictionary(order => order, order => new Ledger(order));
const int delayMs = 10;
app.MapGet("/waiting/{order}", async (string order) =>
{
    await ledgers[order].Waiting.Task.WaitAsync(TimeSpan.FromSeconds(30));
    return Results.Ok();
});
app.MapPost("/cancelled/{order}", (string order) =>
{
    ledgers[order].Cancel();
    return Results.Ok();
});
app.MapMethods("/provider/{order}/{action}", ["GET", "POST"],
    async (string order, string action, HttpRequest request) =>
    {
        await Task.Delay(delayMs);
        return await ledgers[order].Call(action, request);
    });
app.Urls.Add("http://127.0.0.1:0");
await app.StartAsync();
long accepted = DateTimeOffset.UtcNow.Ticks;

async Task<JsonElement> Launch(string order, string role)
{
    var info = new ProcessStartInfo("dotnet") { RedirectStandardOutput = true };
    foreach (var arg in new[] { typeof(Shipping).Assembly.Location, "worker", host, app.Urls.Single(),
        order, role, accepted.ToString() })
        info.ArgumentList.Add(arg);
    using var child = Process.Start(info)!;
    string data = await child.StandardOutput.ReadToEndAsync().WaitAsync(TimeSpan.FromSeconds(55));
    await child.WaitForExitAsync();
    var messages = data.Split('\n', StringSplitOptions.RemoveEmptyEntries)
        .Select(line => JsonSerializer.Deserialize<JsonElement>(line)).ToArray();
    if (child.ExitCode == 2)
    {
        Console.WriteLine(messages.Last());
        Environment.Exit(0);
    }
    // Known outcomes, including the intentional exit, are checked against the
    // expected case during replay. Unexpected process failures stop collection.
    if (child.ExitCode is not (0 or 79))
        throw new InvalidOperationException($"{order} {role} worker exited with {child.ExitCode}");
    return JsonSerializer.SerializeToElement(new { worker = child.Id, exit = child.ExitCode, messages });
}

await using var db = NpgsqlDataSource.Create($"Host={host};Database=postgres;Username=postgres;Password=fixture-only");
var observer = new PostgresProcessDurableStore(db, new("orders"));
async Task<object> Inspect(string order)
{
    var state = await observer.LoadAsync(OperationContext.Create(), new(order))
        ?? throw new InvalidDataException("Missing order");
    var lease = state.WorkerLease ?? throw new InvalidDataException("Missing lease");
    var checkpoint = state.Checkpoint;
    return new
    {
        revision = state.Revision.Ordinal, owner = lease.Owner, fence = lease.Fence.Ordinal,
        mode = checkpoint.Control.Mode.ToString(),
        terminal = checkpoint.Continuation.Terminal.Kind.ToString(),
        phase = checkpoint.Continuation.CancellationFinalization?.Phase.ToString(),
        operations = checkpoint.DurableOperations.ToDictionary(
            op => op.Request.Contract.Definition.DefinitionId.Value, op => op.Status.ToString())
    };
}

List<object> cases = [];
for (int i = 0; i < schedule.Length; i++)
{
    string order = schedule[(trial + i) % schedule.Length];
    var start = await Launch(order, "start");
    var cut = await Inspect(order);
    JsonElement? recovery = null;
    if (order.StartsWith("crash-"))
    {
        await Task.Delay(TimeSpan.FromSeconds(4));
        recovery = await Launch(order, "resume");
    }
    var final = await Inspect(order);
    var replay = await Launch(order, "replay");
    var after = await Inspect(order);
    cases.Add(new { order, start, cut, recovery, final, replay, after, ledger = ledgers[order].Events });
}
await app.StopAsync();
Console.WriteLine(JsonSerializer.Serialize(new
{
    trial, count, delayMs, strategies = schedule, cases
}));

// The provider owns the effects, including a stable receipt for each reversal.
// A blocked authorization is released only after cancellation is durable.
sealed class Ledger(string order)
{
    readonly Dictionary<string, string> keys = [];
    readonly HashSet<string> effects = [];
    readonly TaskCompletionSource cancelled = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public TaskCompletionSource Waiting { get; } = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public List<object> Events { get; } = [];

    public void Cancel()
    {
        Events.Add(new { action = "cancel" });
        cancelled.SetResult();
    }

    public async Task<IResult> Call(string action, HttpRequest request)
    {
        var worker = request.Headers["X-Worker"].ToString();
        var key = request.Headers["Idempotency-Key"].ToString();
        var payload = request.Headers["X-Payload"].ToString();
        string receipt = $"{order}/{action}";
        bool lookup = request.Method == "GET";
        if (key.Length == 0 || (keys.TryGetValue(action, out var prior) && prior != key))
            return Results.BadRequest();
        keys[action] = key;
        Events.Add(new { action, worker, payload, lookup });
        if (lookup)
            return effects.Contains(action) ? Results.Text(receipt) : Results.NotFound();

        void Apply()
        {
            if (effects.Add(action)) Events.Add(new { action = $"applied-{action}" });
        }

        if (action == "authorize" && order != "queued")
        {
            if (order == "lost") Apply();
            Waiting.SetResult();
            await cancelled.Task.WaitAsync(TimeSpan.FromSeconds(30));
            if (order is "lost" or "refused")
            {
                Events.Add(new { action = order == "lost" ? "timeout" : "declined" });
                return Results.StatusCode(order == "lost" ? 504 : 409);
            }
        }
        Apply();
        return Results.Text(receipt);
    }
}
