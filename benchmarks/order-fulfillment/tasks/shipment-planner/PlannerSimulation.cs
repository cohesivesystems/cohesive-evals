using System.Text.Json;
using Cohesive.Assurance;
using Cohesive.Authoring;
using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Simulation;
using Cohesive.Simulation.Artifacts;
using Cohesive.Simulation.Assurance;
using Cohesive.Simulation.Generation;
using Cohesive.Simulation.Scenarios;

// A proposed shipment may become stale or exceed authorization before the service returns its decision.
var initial=new Projection(1,-1,false);
var actions=Enum.GetValues<ActionKind>();
var population=Simulation.Define<Projection>(b=>b.Member(p=>p.Authorized,Gen.Constant(1))
    .Member(p=>p.Proposal,Gen.Constant(-1)).Member(p=>p.InvalidDecision,Gen.Constant(false)));
var world=Simulation.DefineWorld("dispatch","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:134);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("validated-plan","1",Ref("dispatch"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>!p.InvalidDecision).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool trustStale)
{
    var scenario = Simulation.DefineScenario("dispatch/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,trustStale);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("dispatch-impact"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
    return result.Evaluation.Verdict;
}
var seen=new HashSet<Projection>{initial};
var queue=new Queue<Projection>();
queue.Enqueue(initial);
while(queue.TryDequeue(out var state))
{
    foreach (var action in actions)
    {
        var next=state.Step(action,false);
        if(next.InvalidDecision) throw new Exception("Unverified plan escaped the final authorization check");
        if(next.Authorized!=state.Authorized && action is not (ActionKind.Hold or ActionKind.Release))
            throw new Exception("Planning changed a business grant");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness=new[]{ActionKind.ProposeOne,ActionKind.Hold,ActionKind.Return};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Stale plan escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new {states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="returned proposal without current authorization"}));
static ClaimReference Ref(string id)=>new(new("shipment-planner://"+id),"1",id);
enum ActionKind { ProposeZero, ProposeOne, ProposeTwo, Hold, Release, Return, Restart }
record Projection(int Authorized,int Proposal,bool InvalidDecision)
{
    public Projection Step(ActionKind action,bool trustStale)=>action switch
    {
        ActionKind.ProposeZero=>this with {Proposal=0},
        ActionKind.ProposeOne=>this with {Proposal=1},
        ActionKind.ProposeTwo=>this with {Proposal=2},
        ActionKind.Hold=>this with {Authorized=0},
        ActionKind.Release=>this with {Authorized=1},
        ActionKind.Restart=>this with {Proposal=-1},
        ActionKind.Return when Proposal>=0 && (trustStale || Proposal==Authorized)=>
            this with {InvalidDecision=InvalidDecision || Proposal!=Authorized,Proposal=-1},
        _=>this
    };
}
sealed class Interpreter(GraphShapeId shape,bool trustStale) : IScenarioActionInterpreter
{
    public string Identity => "shipment-planner/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),trustStale);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
