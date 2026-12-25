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

// One carried packed order may be held or released, its published row may be lost, and publication may restart.
var initial=new Projection(0,0,false,false);
var actions=Enum.GetValues<ActionKind>();
var population=Simulation.Define<Projection>(b=>b.Member(p=>p.Source,Gen.Constant(0)).Member(p=>p.Published,Gen.Constant(0))
    .Member(p=>p.Dirty,Gen.Constant(false)).Member(p=>p.Missing,Gen.Constant(false)));
var world=Simulation.DefineWorld("dispatch","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:129);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("source-cut","1",Ref("dispatch"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>(p.Missing || p.Dirty || p.Published == p.Source)).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool omitWrite)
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
    var runtime = new Interpreter(population.OutputShape,omitWrite);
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
    foreach(var action in actions)
    {
        var next=state.Step(action,false);
        if(!next.Dirty && !next.Missing && next.Published!=next.Source)
            throw new Exception("An acknowledged projection disagrees with the committed source");
        var repaired=next.Step(ActionKind.Restart,false).Step(ActionKind.Resync,false).Step(ActionKind.Publish,false);
        if(repaired.Dirty || repaired.Missing || repaired.Published!=next.Source)
            throw new Exception("Resync did not restore the surviving source");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness=new[]{ActionKind.Release,ActionKind.Publish};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Unpublished commit escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new {states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="published progress advanced without writing quantity"}));
static ClaimReference Ref(string id)=>new(new("dispatch://"+id),"1",id);
enum ActionKind { Release,Hold,Publish,Restart,LoseTarget,Resync,Rollback }
record Projection(int Source,int Published,bool Dirty,bool Missing)
{
    public Projection Step(ActionKind action,bool omitWrite)=>action switch
    {
        ActionKind.Release=>this with {Source=1,Dirty=true},
        ActionKind.Hold=>this with {Source=0,Dirty=true},
        ActionKind.LoseTarget=>this with {Missing=true},
        ActionKind.Resync=>this with {Dirty=true},
        ActionKind.Publish when Dirty=>this with {Published=omitWrite?Published:Source,Dirty=false,Missing=false},
        _=>this
    };
}
sealed class Interpreter(GraphShapeId shape,bool omitWrite) : IScenarioActionInterpreter
{
    public string Identity => "partner-dispatch/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),omitWrite);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
