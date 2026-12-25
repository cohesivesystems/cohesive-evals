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

// One order has four committed held units, two previously shipped before deadline.
// Three independently deliverable confirmations fall at deadline, after deadline, and at next midnight.
var initial=new Cut(0,0,0,0,2,true);
var actions=Enum.GetValues<ActionKind>();
var population=Simulation.Define<Cut>(b=>b.Member(x=>x.Mask,Gen.Constant(0)).Member(x=>x.Timely,Gen.Constant(0))
    .Member(x=>x.Shipped,Gen.Constant(0)).Member(x=>x.Snapshot,Gen.Constant(0))
    .Member(x=>x.Published,Gen.Constant(2)).Member(x=>x.Valid,Gen.Constant(true)));
var world=Simulation.DefineWorld("daily","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:116);
var input=new ExpressionAuthoring().Input<Cut>("cut");
var claim=Claim.Define("correct-report","1",Ref("daily"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>p.Valid).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool countCopies)
{
    var scenario = Simulation.DefineScenario("reports/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,countCopies);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("daily-reconstruction"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
    return result.Evaluation.Verdict;
}
var seen=new HashSet<Cut>{initial};
var queue=new Queue<Cut>();
queue.Enqueue(initial);
while(queue.TryDequeue(out var state))
{
    foreach(var action in actions)
    {
        var next=state.Step(action,false);
        if(!next.Valid || !next.Step(ActionKind.TakeSnapshot,false).Valid)
            throw new Exception($"Historical report lost its snapshot after {action} from {state}");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness=new[]{ActionKind.AfterDeadline,ActionKind.AfterDeadline,ActionKind.TakeSnapshot};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Duplicate-delivery mutant survived");
Console.WriteLine(JsonSerializer.Serialize(new{states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="duplicate confirmation reduced historical held backlog twice"}));
static ClaimReference Ref(string id)=>new(new("daily://"+id),"1",id);
enum ActionKind { AtDeadline,AfterDeadline,NextMidnight,Rollback,TakeSnapshot,ReadSnapshot,Restart }
record Cut(int Mask,int Timely,int Shipped,int Snapshot,int Published,bool Valid)
{
    // Encode the on-time flag and held backlog together so mixed-version reads are observable.
    static int Oracle(int mask)=>((mask&1)!=0?10:0) + Math.Max(0,2-((mask&1)!=0?2:0)-((mask&2)!=0?1:0));
    public Cut Step(ActionKind action,bool countCopies)
    {
        if(action==ActionKind.TakeSnapshot)
        {
            var value=(Timely>=2?10:0)+Math.Max(0,2-Shipped);
            return this with {Snapshot=Mask,Published=value,Valid=value==Oracle(Mask)};
        }
        if(action==ActionKind.ReadSnapshot)
            return this with {Valid=Published==Oracle(Snapshot)};
        if(action==ActionKind.Restart)
            return this with {Snapshot=0,Published=Oracle(0)};
        var bit=action switch {ActionKind.AtDeadline=>1,ActionKind.AfterDeadline=>2,ActionKind.NextMidnight=>4,_=>0};
        if(bit==0 || (!countCopies && (Mask&bit)!=0)) return this;
        return this with {Mask=Mask|bit,Timely=Timely+(bit==1?2:0),Shipped=Shipped+(bit==1?2:bit==2?1:0)};
    }
}
sealed class Interpreter(GraphShapeId shape,bool countCopies) : IScenarioActionInterpreter
{
    public string Identity => "warehouse-report/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Cut>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),countCopies);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
