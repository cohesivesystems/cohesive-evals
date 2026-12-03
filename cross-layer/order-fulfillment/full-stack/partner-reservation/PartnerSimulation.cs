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

// A lost acknowledgement or process death clears volatile receipt evidence. External facts survive.
var initial = new Reservation(false,0,false,false,0);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Reservation>(b => b.Member(p=>p.Admitted,Gen.Constant(false))
    .Member(p=>p.External,Gen.Constant(0)).Member(p=>p.Receipt,Gen.Constant(false))
    .Member(p=>p.Offline,Gen.Constant(false)).Member(p=>p.Revision,Gen.Constant(0)));
var world=Simulation.DefineWorld("partner","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:112);
var input=new ExpressionAuthoring().Input<Reservation>("reservation");
var claim=Claim.Define("one-partner-reservation","1",Ref("partner"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include)
    .Require(input,ClaimInputRole.State,s=>s.External<=1 && s.Revision<=s.External && s.Revision<=1).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool freshKey)
{
    var scenario = Simulation.DefineScenario("reservation/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,freshKey);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("durable-intent"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
    return result.Evaluation.Verdict;
}
var seen=new HashSet<Reservation>{initial};
var queue=new Queue<Reservation>();
queue.Enqueue(initial);
while(queue.TryDequeue(out var state))
{
    foreach(var action in actions)
    {
        var next=state.Step(action,false);
        if(next.External>1 || next.Revision>next.External || next.Revision<state.Revision)
            throw new Exception($"Invalid after {action} from {state}");
        if(next.Admitted)
        {
            var recovered=next.Step(ActionKind.Available,false).Step(ActionKind.Submit,false)
                .Step(ActionKind.Lookup,false).Step(ActionKind.Record,false);
            if(recovered.Revision!=1 || recovered.External!=1) throw new Exception("Could not recover");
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
var witness=new[]{ActionKind.Admit,ActionKind.DropReply,ActionKind.Restart,ActionKind.Available,ActionKind.Submit};
if(await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Duplicate commitment escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new{states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="new key after ambiguous external commitment"}));
static ClaimReference Ref(string id)=>new(new("partner://"+id),"1",id);
enum ActionKind { Admit, ConflictingReplay, Submit, DropReply, Lookup, Unavailable, Available, Restart, Record }
record Reservation(bool Admitted,int External,bool Receipt,bool Offline,int Revision)
{
    public Reservation Step(ActionKind action,bool freshKey)=>action switch
    {
        ActionKind.Admit=>this with {Admitted=true},
        ActionKind.Submit or ActionKind.DropReply when Admitted && !Offline && Revision==0 =>
            this with {External=freshKey?External+1:1,Receipt=action==ActionKind.Submit,Offline=action==ActionKind.DropReply},
        ActionKind.Lookup when !Offline && External>0=>this with {Receipt=true},
        ActionKind.Unavailable=>this with {Offline=true}, ActionKind.Available=>this with {Offline=false},
        ActionKind.Restart=>this with {Receipt=false}, ActionKind.Record when Receipt=>this with {Revision=1},
        _=>this
    };
}
sealed class Interpreter(GraphShapeId shape,bool freshKey) : IScenarioActionInterpreter
{
    public string Identity => "partner-reservation/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Reservation>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),freshKey);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
