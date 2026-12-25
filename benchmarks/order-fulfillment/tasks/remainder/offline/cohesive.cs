using Cohesive.Transitions.Assurance;
using Fulfillment.Application;
using System.Text.Json;

var transitions = new FulfillmentDomain().OrderTransitions;
var quantities = new[] { -1, 0, 1, 2, 3, 4, int.MaxValue }.Select(q => new OrderQuantity(q)).ToArray();
var runner = TransitionAssurance.ForSequences<Order>()
    .Command("pack", transitions.Pack)
    .Command("unpack", transitions.Unpack)
    .Command("hold", transitions.ChangeHold, new HoldSetting(true))
    .Command("release", transitions.ChangeHold, new HoldSetting(false))
    .Commands(transitions.Ship, quantities, q => $"ship:{q.Quantity}")
    .Commands(transitions.ReleaseQuantity, quantities, q => $"release-quantity:{q.Quantity}");
var seed = new Order("legacy", FulfillmentStoragePolicy.LocalPartition, OrderStatus.Packed, true, 3);
var paths = JsonSerializer.Deserialize<string[][]>(Console.In.ReadToEnd())!;
var traces = paths.Select(path => runner.ExecuteSequence(seed, path).Select(step => new {
    accepted = step.IsAccepted, status = step.State.Status.ToString(), held = step.State.ShippingHold,
    remaining = step.State.Remaining, released = step.State.Released
}));
Console.WriteLine(JsonSerializer.Serialize(traces));
