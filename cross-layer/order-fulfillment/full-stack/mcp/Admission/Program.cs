using System.Diagnostics;
using System.Text.Json;
using ModelContextProtocol.Client;

var root = Path.GetFullPath(args[0]);
var launch = JsonDocument.Parse(File.ReadAllText(args[1])).RootElement.GetProperty("mcpServers").GetProperty("cohesive");
using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(3));
var token = timeout.Token;
var calls = new List<string>();
await using var client = await McpClient.CreateAsync(new StdioClientTransport(new()
{
    Command = launch.GetProperty("command").GetString()!,
    Arguments = launch.GetProperty("args").Deserialize<string[]>()!
}), cancellationToken: token);
async Task<JsonElement> Call(string name, Dictionary<string,object?>? args = null)
{
    var started = Stopwatch.StartNew();
    var result = await client.CallToolAsync(name, args, cancellationToken: token);
    while (name == "workspace" && result.IsError == true && started.Elapsed < TimeSpan.FromSeconds(5)
        && JsonSerializer.Serialize(result.Content).Contains("Could not find file", StringComparison.Ordinal))
    {
        await Task.Delay(100, token);
        result = await client.CallToolAsync(name, args, cancellationToken: token);
    }
    if (result.IsError == true || result.StructuredContent == null)
        throw new Exception(name + ": " + JsonSerializer.Serialize(result.Content));
    calls.Add(name);
    return result.StructuredContent.Value;
}

var names = (await client.ListToolsAsync(cancellationToken: token)).Select(t => t.Name).Order().ToArray();
string[] expectedTools = ["check","compare","compatibility","impact","inspect","learn","references","resolve","workspace"];
var sdkLookup = args.Length == 4 && args[2] == "--sdk-query";
var serviceInspection = args.Length == 4 && args[2] == "--service";
if (serviceInspection) expectedTools = [.. expectedTools.Append("lookup").Order()];
if (sdkLookup) expectedTools = [.. expectedTools.Append("sdk").Order()];
if (!names.SequenceEqual(expectedTools)) throw new Exception("Unexpected tool manifest");
if (!serviceInspection) await Call("learn");
var baseline = await Call("workspace");
var snapshot = baseline.GetProperty("snapshotId").GetString();
if (baseline.GetProperty("changedInputs").GetArrayLength() != 0) throw new Exception("Stale checkpoint");
if (serviceInspection)
{
    var id = args[3];
    var target = new Dictionary<string, object?> { ["expectedSnapshot"] = snapshot, ["id"] = id };
    var serviceDocument = (await Call("inspect", target)).GetProperty("result");
    var subject = serviceDocument.GetProperty("subject");
    if (subject.GetProperty("kind").GetString() != "service" || subject.GetProperty("id").GetString() != id)
        throw new Exception($"Unexpected service for {id}");
    var operations = serviceDocument.GetProperty("value").GetProperty("definition").GetProperty("operations")
        .EnumerateArray().ToDictionary(op => op.GetProperty("id").GetString()!,
            op => op.GetProperty("authorizationRequirements").EnumerateArray()
                .Select(requirement => requirement.GetProperty("id").GetString()).ToArray());
    var validation = (await Call("check", target)).GetProperty("result").GetProperty("items").EnumerateArray().Single();
    if (validation.GetProperty("id").GetString() != id || !validation.GetProperty("isValid").GetBoolean()
        || !validation.GetProperty("domainValidationAvailable").GetBoolean())
        throw new Exception($"Service validation failed for {id}");
    Console.WriteLine(JsonSerializer.Serialize(new { snapshot, subject, operations, calls }));
    return;
}
if (sdkLookup)
{
    foreach (var (name, fragment) in new[]
    {
        ("PostgresLocalTransition.ApplyAsync", "ActivationId invocation"),
        ("PostgresTransitionResult.Kind", "TransitionDecisionKind Kind"),
        ("TransitionOutcomeDisposition", "DomainRejected"),
        ("TransitionAssurance.Prepare", "TransitionProbe"),
        ("Simulation.Define", "PocoGenerationDefinition")
    })
    {
        var lookup = await Call("sdk", new() { ["query"] = name });
        var items = lookup.GetProperty("result").GetProperty("items");
        if (!items.EnumerateArray().Any(item => item.GetProperty("signature").GetString()!.Contains(fragment)))
            throw new Exception($"SDK lookup failed for {name}");
    }
}
if (sdkLookup || (args.Length == 4 && args[2] == "--query"))
{
    var query = args[3];
    var examples = new Dictionary<string, int>();
    foreach (var topic in new[] { "postgres-transactions", "machine-replay", "query-export" })
    {
        var lesson = await Call("learn", new() { ["topic"] = topic });
        var content = lesson.GetProperty("content").GetString()!;
        if (content.Length is 0 or > 2400) throw new Exception($"Unexpected guidance for {topic}");
        examples.Add(topic, content.Length);
    }
    var candidates = await Call("resolve", new() { ["query"] = query, ["expectedSnapshot"] = snapshot });
    var subject = candidates.GetProperty("result").GetProperty("items").EnumerateArray()
        .Single(item => item.GetProperty("id").GetString() == query);
    var target = new Dictionary<string, object?> { ["id"] = query, ["expectedSnapshot"] = snapshot };
    await Call("inspect", target);
    var page = (await Call("check", target)).GetProperty("result");
    var check = page.GetProperty("items").EnumerateArray().Single();
    if (page.GetProperty("total").GetInt32() != 1 || check.GetProperty("id").GetString() != query
        || !check.GetProperty("isValid").GetBoolean() || !check.GetProperty("domainValidationAvailable").GetBoolean())
        throw new Exception($"Query validation failed for {query}");
    Console.WriteLine(JsonSerializer.Serialize(new { snapshot, subject, check, examples, calls }));
    return;
}
if (args.Length == 3)
{
    var id = args[2];
    await Call("inspect", new() { ["id"] = id, ["expectedSnapshot"] = snapshot });
    Console.WriteLine(JsonSerializer.Serialize(new { snapshot, inspected = id, changedInputs = 0 }));
    return;
}
const string ship = "example/order/ship";
var ids = new Dictionary<string,object?> { ["id"] = ship, ["expectedSnapshot"] = snapshot };
var resolved = await Call("resolve", new() { ["query"] = ship, ["expectedSnapshot"] = snapshot });
if (!resolved.GetProperty("result").GetProperty("items").EnumerateArray().Any(i => i.GetProperty("id").GetString() == ship))
    throw new Exception("Missing shipping transition");
await Call("inspect", ids);
await Call("references", ids);
await Call("impact", ids);
int count = 0;
int? offset = 0;
while (offset.HasValue)
{
    var checks = (await Call("check", new() { ["expectedSnapshot"] = snapshot, ["limit"] = 100, ["offset"] = offset })).GetProperty("result");
    foreach (var document in checks.GetProperty("items").EnumerateArray())
    {
        if (!document.GetProperty("isValid").GetBoolean()) throw new Exception(document.GetRawText());
        count++;
    }
    offset = checks.TryGetProperty("nextOffset", out var next) && next.ValueKind == JsonValueKind.Number ? next.GetInt32() : null;
}

var source = Path.Combine(root, "src/Fulfillment.Application/FulfillmentDomain.cs");
var originalBytes = await File.ReadAllBytesAsync(source, token);
var original = await File.ReadAllTextAsync(source, token);
const string guard = ".Requires((order, input) => input.Quantity > 0";
if (original.Split(guard).Length != 2) throw new Exception("Shipping edit anchor drifted");
const string inspection = "example/order/check-hold";
const string declaration = "public Transition<Order, Unit, bool> Pack { get; }";
const string assignment = "Pack = orders.Transition<bool>(";
if (original.Split(declaration).Length != 2 || original.Split(assignment).Length != 2)
    throw new Exception("New declaration fixture drifted");
string? edited;
try
{
    var changed = original.Replace(guard, guard.Replace("> 0", "> 1"))
        .Replace(declaration, declaration + "\n    public Transition<Order, Unit, bool> CheckHold { get; }")
        .Replace(assignment, "CheckHold = orders.Transition<bool>(new(\"" + inspection + "\"), new(\"1\"), t => t.Return(true));\n        " + assignment);
    await File.WriteAllTextAsync(source, changed, token);
    if ((await Call("workspace")).GetProperty("changedInputs").GetArrayLength() == 0) throw new Exception("Missed source change");
    await Export();
    edited = (await Call("workspace")).GetProperty("snapshotId").GetString();
    await Call("inspect", new() { ["id"] = inspection, ["expectedSnapshot"] = edited });
    var compared = await Call("compare", new() { ["baselineSnapshot"] = snapshot, ["expectedSnapshot"] = edited, ["limit"] = 100 });
    if (!compared.GetProperty("result").GetProperty("changes").GetProperty("items").EnumerateArray()
        .Any(i => i.GetProperty("id").GetString() == ship)) throw new Exception("Missed shipping semantic change");
}
finally
{
    await File.WriteAllBytesAsync(source, originalBytes);
    await Export();
}
// The host exporter renames the bundle atomically. A Docker Desktop bind mount
// may briefly expose its previous entry after the host process exits.
var until = Stopwatch.StartNew();
while (true)
{
    var restored = await Call("workspace");
    if (restored.GetProperty("snapshotId").GetString() == snapshot && restored.GetProperty("changedInputs").GetArrayLength() == 0) break;
    if (until.Elapsed > TimeSpan.FromSeconds(5)) throw new Exception($"Baseline {snapshot} was not restored: {restored.GetRawText()}");
    await Task.Delay(100, token);
}
Console.WriteLine(JsonSerializer.Serialize(new { tools = names, calls, documents = count, snapshot, edited, addedTransitionInspected = inspection }));

async Task Export()
{
    var command = new ProcessStartInfo("dotnet") { WorkingDirectory = root, RedirectStandardOutput = true };
    foreach (var a in new[] {"run", "--no-restore", "--project", "Development", "--", root}) command.ArgumentList.Add(a);
    using var process = Process.Start(command)!;
    await process.StandardOutput.ReadToEndAsync(token);
    await process.WaitForExitAsync(token);
    if (process.ExitCode != 0) throw new Exception("Model export failed");
}
