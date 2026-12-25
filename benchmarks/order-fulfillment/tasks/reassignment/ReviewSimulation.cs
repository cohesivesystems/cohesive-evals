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

// Three serialized moves have alternating parent pairs. Each committed event needs its own receipt.
var initial = new Review(0,0,0,0,false,false);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Review>(b => b.Member(p=>p.Moves,Gen.Constant(0))
    .Member(p=>p.Checkpoint,Gen.Constant(0)).Member(p=>p.Items,Gen.Constant(0))
    .Member(p=>p.Indexed,Gen.Constant(0)).Member(p=>p.ReviewsPaused,Gen.Constant(false))
    .Member(p=>p.SearchPaused,Gen.Constant(false)));
var world=Simulation.DefineWorld("reviews","1",b=>b.Population("queues",1,population).Exemplar("B","queues",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:110);
var input=new ExpressionAuthoring().Input<Review>("review");
var claim=Claim.Define("one-per-event","1",Ref("reviews"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include)
    .Require(input,ClaimInputRole.State,r=>r.Items==r.Checkpoint && r.Items<=r.Moves && r.Indexed<=r.Moves).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool coalesce)
{
    var scenario = Simulation.DefineScenario("review/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("consumer","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "consumer", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,coalesce);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("event-identity"),Ref(runtime.Identity),runtime.Identity,"consumer"));
    return result.Evaluation.Verdict;
}
var seen=new HashSet<Review>{initial};
var queue=new Queue<Review>();
queue.Enqueue(initial);
while(queue.TryDequeue(out var state))
{
    foreach(var action in actions)
    {
        var next=state.Step(action,false);
        if(next.Items!=next.Checkpoint || next.Items>next.Moves || next.Indexed>next.Moves ||
            (state.SearchPaused && next.Indexed!=state.Indexed) || (state.ReviewsPaused && state.Items!=next.Items))
            throw new Exception($"Invalid state after {action} from {state}");
        var settled=next.Step(ActionKind.ResumeReviews,false).Step(ActionKind.ResumeSearch,false)
            .Step(ActionKind.Index,false).Step(ActionKind.Deliver,false);
        if(settled.Items!=settled.Moves || settled.Indexed!=settled.Moves) throw new Exception("Recovery failed");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness=new[]{ActionKind.Move,ActionKind.Move,ActionKind.Move,ActionKind.Deliver};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Merged distinct moves escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new{states=seen.Count, edges=seen.Count*actions.Length,
    seeds=64,stepsPerSeed=32,detected="identical parent pair incorrectly collapsed across distinct events"}));
static ClaimReference Ref(string id)=>new(new("review://"+id),"1",id);
enum ActionKind { Move, Abort, Index, Deliver, Replay, PauseSearch, ResumeSearch, PauseReviews, ResumeReviews, Restart }
record Review(int Moves,int Checkpoint,int Items,int Indexed,bool ReviewsPaused,bool SearchPaused)
{
    public Review Step(ActionKind action,bool coalesce)=>action switch
    {
        ActionKind.Move when Moves<3=>this with {Moves=Moves+1},
        ActionKind.Index when !SearchPaused=>this with {Indexed=Moves},
        ActionKind.Deliver or ActionKind.Replay when !ReviewsPaused=>this with {Checkpoint=Moves,Items=coalesce?Math.Min(2,Moves):Moves},
        ActionKind.PauseReviews=>this with {ReviewsPaused=true}, ActionKind.ResumeReviews=>this with {ReviewsPaused=false},
        ActionKind.PauseSearch=>this with {SearchPaused=true}, ActionKind.ResumeSearch=>this with {SearchPaused=false},
        _=>this
    };
}
sealed class Interpreter(GraphShapeId shape,bool coalesce) : IScenarioActionInterpreter
{
    public string Identity => "warehouse-review/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Review>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),coalesce);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
