using System.Text.Json;
using Cohesive.Transitions.Assurance;
using Fulfillment.Application;

var transitions = new FulfillmentDomain().OrderTransitions;
var quantities = new[]{-1,0,1,2,3,4,int.MaxValue}.Select(q=>new OrderQuantity(q)).ToArray();
var model = TransitionAssurance.ForSequences<Order>()
    .Command("hold", transitions.ChangeHold, new HoldSetting(true))
    .Command("release", transitions.ChangeHold, new HoldSetting(false))
    .Command("pack", transitions.Pack).Command("unpack", transitions.Unpack)
    .Commands(transitions.ReleaseQuantity,quantities,q=>$"release-quantity:{q.Quantity}")
    .Commands(transitions.Ship,quantities,q=>$"ship:{q.Quantity}");
var seed = new Order("legacy",FulfillmentStoragePolicy.LocalPartition,OrderStatus.Packed,true,3);
var suite = model.SelectSequences(seed,new SequenceSelectionOptions {MaxSequences=12,MaxStepsPerSequence=4});
Console.WriteLine(JsonSerializer.Serialize(new {suite.CandidateCount,suite.SearchTruncated,
    paths=suite.Sequences.Select(s=>s.Commands.ToArray()).ToArray()}));
