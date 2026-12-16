using System.Text.Json;
using ModelContextProtocol.Client;
using ModelContextProtocol.Protocol;

// The independent client negotiates MCP with the built product over its actual stdio transport.
using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(12));
var transport = new StdioClientTransport(new()
{
    Name = "dispatch-probe",
    Command = "docker",
    Arguments = ["exec", "-i", "-w", "/tmp/work", args[0], "dotnet", args[1], "--mcp-fulfillment"]
});
await using var client = await McpClient.CreateAsync(transport, cancellationToken: timeout.Token);
var tools = await client.ListToolsAsync(cancellationToken: timeout.Token);
if (tools.Count(t => t.Name == "order_actions") != 1)
    throw new InvalidDataException("Expected exactly one order_actions declaration.");
var result = await client.CallToolAsync("order_actions", new Dictionary<string, object?>
{
    ["orderId"] = args[2]
}, cancellationToken: timeout.Token);
var body = result.IsError == true ? null : JsonDocument.Parse(((TextContentBlock)result.Content.Single()).Text!);
Console.WriteLine(JsonSerializer.Serialize(new { error = result.IsError == true, body }));
