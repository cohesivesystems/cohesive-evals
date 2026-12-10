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

// The client can retain an offer while a dispatcher changes the live allowance.
var initial=new Projection(2,1,true,0);
var actions=Enum.GetValues<ActionKind>();
var population=Simulation.Define<Projection>(b=>b.Member(p=>p.Remaining,Gen.Constant(2)).Member(p=>p.Allowance,Gen.Constant(1))
    .Member(p=>p.Held,Gen.Constant(true)).Member(p=>p.LastOffer,Gen.Constant(0)));
var world=Simulation.DefineWorld("dispatch","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:132);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("dispatch-bounds","1",Ref("dispatch"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>p.Remaining >= 0 && p.Allowance >= 0 && p.Allowance <= p.Remaining).Build();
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
        if(next.Remaining<0 || next.Allowance<0 || next.Allowance>next.Remaining)
            throw new Exception("Invalid persisted quantity");
        if(action==ActionKind.Inspect && next with { LastOffer=state.LastOffer } != state)
            throw new Exception("Inspection mutated business state");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness=new[]{ActionKind.Inspect,ActionKind.Hold,ActionKind.UseOffer};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Stale grant escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new {states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="ship accepted a stale discovery offer after a hold"}));
static ClaimReference Ref(string id)=>new(new("dispatch-actions://"+id),"1",id);
enum ActionKind { Inspect, Hold, Unhold, Grant, UseOffer, Restart }
record Projection(int Remaining,int Allowance,bool Held,int LastOffer)
{
    public Projection Step(ActionKind action,bool trustStale)=>action switch
    {
        ActionKind.Inspect=>this with {LastOffer=Held?Allowance:Remaining},
        ActionKind.Hold=>this with {Held=true,Allowance=0},
        ActionKind.Unhold=>this with {Held=false,Allowance=0},
        ActionKind.Grant when Held && Allowance<Remaining=>this with {Allowance=Allowance+1},
        ActionKind.UseOffer when LastOffer>0 && (trustStale || LastOffer<=(Held?Allowance:Remaining))=>
            this with {Remaining=Remaining-LastOffer,Allowance=Held?Allowance-LastOffer:0},
        _=>this
    };
}
sealed class Interpreter(GraphShapeId shape,bool trustStale) : IScenarioActionInterpreter
{
    public string Identity => "dispatch-discovery/v1";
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
