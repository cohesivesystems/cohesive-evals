using Cohesive.Assurance;
using Cohesive.Authoring;
using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Simulation;
using Cohesive.Simulation.Artifacts;
using Cohesive.Simulation.Assurance;
using Cohesive.Simulation.Generation;
using Cohesive.Simulation.Scenarios;
using Cohesive.Transitions.Assurance;
using Fulfillment.Application;
using System.Text.Json;

var pop=Simulation.Define<Snapshot>(b=>b.Member(x=>x.Status,Gen.Constant("Packed"))
    .Member(x=>x.Held,Gen.Constant(true)).Member(x=>x.Remaining,Gen.Constant(3))
    .Member(x=>x.Released,Gen.Constant(0)).Member(x=>x.Valid,Gen.Constant(true)));
var world=Simulation.DefineWorld("fulfillment","1",b=>b.Population("orders",1,pop).Exemplar("order","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:128);
var value=new ExpressionAuthoring().Input<Snapshot>("state");
var claim=Claim.Define("held-shipping","1",Ref("order"),Ref("commands"),Ref("model"),Ref("settings"))
    .AtEveryCommittedState(Ref("order"),InitialStateSelection.Include)
    .Require(value,ClaimInputRole.State,x=>x.Valid && x.Remaining>=0 && x.Released>=0 && x.Released<=x.Remaining).Build();
var transitions=new FulfillmentDomain().OrderTransitions;
var quantities=new[]{-1,0,1,2,3,4,int.MaxValue}.Select(n=>new OrderQuantity(n)).ToArray();
var runner=TransitionAssurance.ForSequences<Order>()
    .Command("pack", transitions.Pack).Command("unpack", transitions.Unpack)
    .Command("hold", transitions.ChangeHold, new HoldSetting(true))
    .Command("release", transitions.ChangeHold, new HoldSetting(false))
    .Commands(transitions.Ship,quantities,q=>$"ship:{q.Quantity}")
    .Commands(transitions.ReleaseQuantity,quantities,q=>$"release-quantity:{q.Quantity}");
var actions=new[]{"pack","unpack","hold","release"}.Concat(quantities.SelectMany(q=>new[]{"ship:"+q.Quantity,"release-quantity:"+q.Quantity})).ToArray();
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    var scenario=Simulation.DefineScenario("offline/orders","1",manifest,DateTimeOffset.UnixEpoch,b=>
    {
        b.Actor("picker","order").Operation<string,bool>("invoke");
        for(int i=0;i<32;i++) b.Action("step-"+i,TimeSpan.FromTicks(i),"picker","invoke",actions[rng.Next(actions.Length)]);
    });
    var interpreter=new Interpreter(pop.OutputShape,runner);
    var result=await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),interpreter,
        new(Ref("commands"),Ref("shipping"),Ref(interpreter.Identity),interpreter.Identity,"picker"));
    if(result.Evaluation.Verdict!=ClaimVerdict.Satisfied) throw new Exception($"Invariant failed on schedule {seed}");
}
Console.WriteLine(JsonSerializer.Serialize(new{seeds=64,stepsPerSeed=32,actualTransitionDecisions=2048}));
static ClaimReference Ref(string id)=>new(new("lifecycle://"+id),"1",id);
record Snapshot(string Status,bool Held,int Remaining,int Released,bool Valid);
sealed class Interpreter(GraphShapeId shape,SequenceProbe<Order> runner):IScenarioActionInterpreter
{
    public string Identity=>"lifecycle/actual";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Snapshot>()!;
        var before=new Order("legacy",FulfillmentStoragePolicy.LocalPartition,Enum.Parse<OrderStatus>(old.Status),
            old.Held,old.Remaining,old.Released);
        var command=ctx.Input.Value!.Value.GetString()!;
        var step=runner.ExecuteSequence(before,[command]).Single();
        var after=step.State;
        bool valid=step.IsAccepted || after==before;
        if(step.IsAccepted && command.StartsWith("ship:",StringComparison.Ordinal))
        {
            int quantity=int.Parse(command.AsSpan(5));
            valid &= quantity>0 && after.Remaining==before.Remaining-quantity &&
                (!before.ShippingHold || (quantity<=before.Released && after.Released==before.Released-quantity));
        }
        var next=new Snapshot(after.Status.ToString(),after.ShippingHold,after.Remaining,after.Released,valid);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(step.IsAccepted));
        if(next==old) return ValueTask.FromResult(ScenarioActionResult.Unchanged(output));
        return ValueTask.FromResult(new ScenarioActionResult(output,
            [ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
