using System.Text.Json;
using Fulfillment.Application;

var options = new JsonSerializerOptions(JsonSerializerDefaults.Web);
while (Console.ReadLine() is { } json)
{
    var snapshot = JsonSerializer.Deserialize<Snapshot>(json, options)!;
    Console.WriteLine(JsonSerializer.Serialize(Pages.Compute("A", snapshot), options));
}
