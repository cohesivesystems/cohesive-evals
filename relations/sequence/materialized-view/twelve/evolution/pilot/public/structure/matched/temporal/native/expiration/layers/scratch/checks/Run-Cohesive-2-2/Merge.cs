using System.Text.Json;
using var current = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0],"result21.json")));
using var future = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0],"result22.json")));
Console.WriteLine(JsonSerializer.Serialize(new {
    names = current.RootElement.GetProperty("names"),
    future = future.RootElement.GetProperty("names"),
    owners = current.RootElement.GetProperty("owners"),
    refresh = future.RootElement.GetProperty("owners")
}));
