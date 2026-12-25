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

// Each request fixes its amount class at admission. Loss clears volatile evidence only.
var initial = new Payment(0,0,0,0,false);
var actions = Enum.GetValues<ActionKind>();
var population=Simulation.Define<Payment>(b=>b.Member(p=>p.Intent,Gen.Constant(0)).Member(p=>p.Decision,Gen.Constant(0))
    .Member(p=>p.Receipt,Gen.Constant(0)).Member(p=>p.Local,Gen.Constant(0)).Member(p=>p.Offline,Gen.Constant(false)));
var world=Simulation.DefineWorld("payment","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:114);
var input=new ExpressionAuthoring().Input<Payment>("payment");
var claim=Claim.Define("retained-decision","1",Ref("payment"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include)
    .Require(input,ClaimInputRole.State,p=>(p.Decision==0 || p.Decision==p.Intent) && (p.Local==0 || p.Local==p.Decision)).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool confuseDecline)
{
    var scenario = Simulation.DefineScenario("payment/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,confuseDecline);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("durable-intent"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
    return result.Evaluation.Verdict;
}
var seen=new HashSet<Payment>{initial};
var queue=new Queue<Payment>();
queue.Enqueue(initial);
while(queue.TryDequeue(out var state))
{
    foreach(var action in actions)
    {
        var next=state.Step(action,false);
        if((next.Decision!=0 && next.Decision!=next.Intent) || (next.Local!=0 && next.Local!=next.Decision) || (state.Local!=0 && state.Local!=next.Local))
            throw new Exception($"Invalid after {action} from {state}");
        if(next.Intent!=0)
        {
            var recovered=next.Step(ActionKind.Available,false).Step(ActionKind.Submit,false)
                .Step(ActionKind.Lookup,false).Step(ActionKind.Record,false);
            if(recovered.Local!=next.Intent || recovered.Decision!=next.Intent) throw new Exception("Could not recover");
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
var witness=new[]{ActionKind.HighAmount,ActionKind.DropReply,ActionKind.Restart,ActionKind.Available,ActionKind.Lookup,ActionKind.Record};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Incorrect retained decline escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new{states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="retained decline was recorded as an approval"}));
static ClaimReference Ref(string id)=>new(new("payment://"+id),"1",id);
enum ActionKind { NormalAmount, HighAmount, Submit, DropReply, Lookup, Unavailable, Available, Restart, Record }
record Payment(int Intent,int Decision,int Receipt,int Local,bool Offline)
{
    // 0 means absent. 1 and 2 distinguish approval from terminal decline.
    public Payment Step(ActionKind action,bool confuseDecline)=>action switch
    {
        ActionKind.NormalAmount when Intent==0=>this with {Intent=1},
        ActionKind.HighAmount when Intent==0=>this with {Intent=2},
        ActionKind.Submit or ActionKind.DropReply when Intent!=0 && !Offline && Local==0=>
            this with {Decision=Intent,Receipt=action==ActionKind.Submit?Intent:0,Offline=action==ActionKind.DropReply},
        ActionKind.Lookup when !Offline && Decision!=0=>this with {Receipt=confuseDecline?1:Decision},
        ActionKind.Unavailable=>this with {Offline=true}, ActionKind.Available=>this with {Offline=false},
        ActionKind.Restart=>this with {Receipt=0}, ActionKind.Record when Receipt!=0=>this with {Local=Receipt},
        _=>this
    };
}
sealed class Interpreter(GraphShapeId shape,bool confuseDecline) : IScenarioActionInterpreter
{
    public string Identity => "payment-authorization/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Payment>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),confuseDecline);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
