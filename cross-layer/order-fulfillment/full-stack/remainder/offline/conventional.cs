using Fulfillment.Application;
using System.Text.Json;

var paths = JsonSerializer.Deserialize<string[][]>(Console.In.ReadToEnd())!;
var traces = paths.Select(path =>
{
    var state = new Order("legacy", OrderStatus.Packed, true, 3);
    return path.Select(text =>
    {
        var parts = text.Split(':');
        var command = parts[0] == "release-quantity" ? OrderCommand.ReleaseQuantity :
            Enum.Parse<OrderCommand>(parts[0], ignoreCase: true);
        var next = state.Apply(command, parts.Length == 2 ? int.Parse(parts[1]) : 1);
        state = next ?? state;
        return new { accepted = next != null, status = state.Status.ToString(), held = state.ShippingHold,
            remaining = state.Remaining, released = state.Released };
    }).ToArray();
});
Console.WriteLine(JsonSerializer.Serialize(traces));
