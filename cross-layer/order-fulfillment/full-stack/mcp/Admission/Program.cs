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
if (!names.SequenceEqual(expectedTools)) throw new Exception("Unexpected tool manifest");
await Call("learn");
var baseline = await Call("workspace");
var snapshot = baseline.GetProperty("snapshotId").GetString();
if (baseline.GetProperty("changedInputs").GetArrayLength() != 0) throw new Exception("Stale checkpoint");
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
string? edited;
try
{
    await File.WriteAllTextAsync(source, original.Replace(guard, guard.Replace("> 0", "> 1")), token);
    if ((await Call("workspace")).GetProperty("changedInputs").GetArrayLength() == 0) throw new Exception("Missed source change");
    await Export();
    edited = (await Call("workspace")).GetProperty("snapshotId").GetString();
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
Console.WriteLine(JsonSerializer.Serialize(new { tools = names, calls, documents = count, snapshot, edited }));

async Task Export()
{
    var command = new ProcessStartInfo("dotnet") { WorkingDirectory = root, RedirectStandardOutput = true };
    foreach (var a in new[] {"run", "--no-restore", "--project", "Development", "--", root}) command.ArgumentList.Add(a);
    using var process = Process.Start(command)!;
    await process.StandardOutput.ReadToEndAsync(token);
    await process.WaitForExitAsync(token);
    if (process.ExitCode != 0) throw new Exception("Model export failed");
}
