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

// Two open revisions, independently completing computations and a final closure.
var initial=new Projection(0,0,0,false,true);
var actions=Enum.GetValues<ActionKind>();
var population=Simulation.Define<Projection>(b=>b.Member(p=>p.Current,Gen.Constant(0)).Member(p=>p.InFlight,Gen.Constant(0))
    .Member(p=>p.Scored,Gen.Constant(0)).Member(p=>p.Offline,Gen.Constant(false)).Member(p=>p.Valid,Gen.Constant(true)));
var world=Simulation.DefineWorld("risk","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:118);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("monotone-score","1",Ref("risk"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>p.Valid && p.Scored<=p.Current).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool allowStale)
{
    var scenario = Simulation.DefineScenario("predict/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,allowStale);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("revision-fence"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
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
        if(!next.Valid || next.Scored<state.Scored || next.Scored>next.Current || (next.Current==3 && next.Visible!=0))
            throw new Exception($"Lost revision fence after {action} from {state}");
        if(next.Current is 1 or 2)
        {
            var recovered=next.Step(ActionKind.Available,false).Step(ActionKind.Dispatch,false)
                .Step(next.Current==1?ActionKind.ReplyOne:ActionKind.ReplyTwo,false);
            if(recovered.Visible!=next.Current) throw new Exception("Recovery did not reach the newest open revision");
        }
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness=new[]{ActionKind.First,ActionKind.Dispatch,ActionKind.Second,ActionKind.Dispatch,ActionKind.ReplyTwo,ActionKind.ReplyOne};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Stale reply escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new{states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="late reply replaced the newer score"}));
static ClaimReference Ref(string id)=>new(new("risk://"+id),"1",id);
enum ActionKind { First,Second,Close,Dispatch,ReplyOne,ReplyTwo,Unavailable,Available,Restart }
record Projection(int Current,int InFlight,int Scored,bool Offline,bool Valid)
{
    internal int Visible=>Current==3?0:Scored;
    public Projection Step(ActionKind action,bool allowStale)
    {
        if(action is ActionKind.ReplyOne or ActionKind.ReplyTwo)
        {
            var revision=action==ActionKind.ReplyOne?1:2;
            if((InFlight&revision)==0 || Offline) return this;
            var written=allowStale?revision:Math.Max(Scored,revision);
            return this with {InFlight=InFlight&~revision,Scored=written,Valid=written>=Scored};
        }
        return action switch
        {
            ActionKind.First=>this with {Current=Math.Max(1,Current)}, ActionKind.Second=>this with {Current=Math.Max(2,Current)},
            ActionKind.Close=>this with {Current=3}, ActionKind.Dispatch when Current is 1 or 2 && !Offline=>this with {InFlight=InFlight|Current},
            ActionKind.Unavailable=>this with {Offline=true}, ActionKind.Available=>this with {Offline=false},
            ActionKind.Restart=>this with {InFlight=0}, _=>this
        };
    }
}
sealed class Interpreter(GraphShapeId shape,bool allowStale) : IScenarioActionInterpreter
{
    public string Identity => "carrier-forecast/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),allowStale);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
