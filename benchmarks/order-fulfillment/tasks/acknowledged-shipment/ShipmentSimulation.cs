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

// Durable receipt, applied effect and volatile worker claim for a single request key.
var initial = new Projection(false, false, 0, false);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Projection>(b => b.Member(p => p.Accepted, Gen.Constant(false))
    .Member(p => p.Claimed, Gen.Constant(false)).Member(p => p.Effects, Gen.Constant(0))
    .Member(p => p.Completed, Gen.Constant(false)));
var world=Simulation.DefineWorld("dispatch","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:136);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("one-shipment-per-receipt","1",Ref("dispatch"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>p.Effects <= 1 && (!p.Completed || p.Effects == 1)).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool forgetApplied)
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
    var runtime = new Interpreter(population.OutputShape,forgetApplied);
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
        if (next.Effects > 1 || next.Completed && next.Effects != 1 ||
            state.Accepted && !next.Accepted || state.Completed && !next.Completed)
            throw new Exception("Retained shipment invariant failed");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness=new[]{ActionKind.Admit,ActionKind.Claim,ActionKind.Apply,ActionKind.Crash,ActionKind.Claim,ActionKind.Apply};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Duplicate shipment escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new {states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="reapplied order after effect commit and worker crash"}));
static ClaimReference Ref(string id)=>new(new("shipment-recovery://"+id),"1",id);
enum ActionKind { Admit, Claim, Apply, Complete, Crash, LoseResponse, Poll }
record Projection(bool Accepted, bool Claimed, int Effects, bool Completed)
{
    public Projection Step(ActionKind action, bool forgetApplied) => action switch
    {
        ActionKind.Admit => this with { Accepted = true },
        ActionKind.Claim when Accepted && !Completed => this with { Claimed = true },
        ActionKind.Apply when Claimed && (Effects == 0 || forgetApplied) => this with { Effects = Effects + 1 },
        ActionKind.Complete when Claimed && Effects > 0 => this with { Completed = true, Claimed = false },
        ActionKind.Crash => this with { Claimed = false },
        _ => this
    };
}
sealed class Interpreter(GraphShapeId shape,bool forgetApplied) : IScenarioActionInterpreter
{
    public string Identity => "shipment-recovery/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),forgetApplied);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
