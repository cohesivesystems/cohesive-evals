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
string[] schedule = ["brief-before", "brief-after", "payment-before", "payment-after", "finish-before", "finish-after"];
await CommitFault.Prepare(host);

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
        keys.TryAdd(id, key);
        if (!history.TryGetValue(order, out var calls)) history[order] = calls = [];
        if (request.Method == "GET")
        {
            calls.Add(effects.Contains(id) ? "found-" + action : "absent-" + action);
            return effects.Contains(id) ? Results.Text(id) : Results.NotFound();
        }
        calls.Add(action);
        if (effects.Add(id)) calls.Add("applied-" + action);
        return Results.Text(id);
    }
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
    if (child.ExitCode != 0)
        throw new InvalidOperationException($"{order} {role} worker exited with {child.ExitCode}");
    return JsonSerializer.SerializeToElement(new { worker = child.Id, exit = child.ExitCode, messages });
}

await using var db = NpgsqlDataSource.Create(CommitFault.Connection(host));
var observer = CommitFault.Store(db);
var model = new Shipping();
async Task<object> Inspect(string order)
{
    var snapshot = await observer.LoadAsync(OperationContext.Create(), new(order))
        ?? throw new InvalidDataException("Order was lost");
    var checkpoint = snapshot.Checkpoint;
    var lease = snapshot.WorkerLease ?? throw new InvalidDataException("Lease was lost");
    return new
    {
        revision = snapshot.Revision.Ordinal, owner = lease.Owner, fence = lease.Fence.Ordinal,
        terminal = checkpoint.Continuation.Terminal.Kind.ToString(),
        trace = checkpoint.Activations[^1].Evidence.Trace[^1].Kind.ToString(),
        bound = checkpoint.Activations.All(a => a.Evidence.Definition == model.Plan.DefinitionReference),
        activations = checkpoint.Activations.Length,
        inbox = checkpoint.Inbox.Length, consumed = checkpoint.Inbox.Count(item => item.Receipt != null),
        operations = checkpoint.DurableOperations.ToDictionary(
            op => op.Request.Contract.Definition.DefinitionId.Value,
            op => new { status = op.Status.ToString(), attempts = op.Attempts.Length,
                lookups = op.Reconciliations.Length, acknowledged = op.Acknowledgement?.Outcome.Value.Value?.String,
                admission = op.Admission?.Disposition.ToString() })
    };
}

List<object> cases = [];
for (int i = 0; i < schedule.Length; i++)
{
    string order = schedule[(trial + i) % schedule.Length];
    var start = await Launch(order, "start");
    var cut = await Inspect(order);
    var initial = history[order].ToArray();
    JsonElement? recovery = null;
    if (!order.StartsWith("brief-"))
    {
        await Task.Delay(TimeSpan.FromSeconds(4));
        recovery = await Launch(order, "resume");
    }
    var final = await Inspect(order);
    var completed = history[order].ToArray();
    var replay = await Launch(order, "replay");
    var after = await Inspect(order);
    cases.Add(new { order, start, cut, initial, recovery, final, completed, replay, after, ledger = history[order] });
}
await app.StopAsync();
Console.WriteLine(JsonSerializer.Serialize(new
{
    trial, count, delayMs, strategies = schedule, cases
}));
