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

// Each bit places one of two line units at B; each dirty bit represents durable outstanding page work.
var initial = new Projection(0, 0, 2, 0, false);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Projection>(b => b.Member(p => p.Lines,Gen.Constant(0))
    .Member(p => p.Dirty,Gen.Constant(0)).Member(p => p.A,Gen.Constant(2))
    .Member(p => p.B,Gen.Constant(0)).Member(p=>p.Paused,Gen.Constant(false)));
var world=Simulation.DefineWorld("allocation","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:126);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("local-coverage","1",Ref("allocation"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>(p.Dirty != 0 || (p.A == 0 && p.B == 2) || (p.A == 1 && p.B == 1) || (p.A == 2 && p.B == 0))).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool omitOld)
{
    var scenario = Simulation.DefineScenario("allocation/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,omitOld);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("allocation-impact"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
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
        if ((next.Dirty & 1) == 0 && next.A != 2-next.AtB || (next.Dirty & 2) == 0 && next.B != next.AtB)
            throw new Exception("A supposedly clean page lost its local allocation");
        var recovered = next.Step(ActionKind.Restart,false).Step(ActionKind.Resume,false)
            .Step(ActionKind.RefreshA,false).Step(ActionKind.RefreshB,false);
        if(recovered.A!=2-next.AtB || recovered.B!=next.AtB || recovered.Dirty!=0)
            throw new Exception("A durable dirty page failed to converge");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness = new[] { ActionKind.MoveFirstB, ActionKind.RefreshB };
if (await Simulate(witness,true)!=ClaimVerdict.Violated) throw new Exception("Missing prior location escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new {states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="only the new location was marked dirty"}));
static ClaimReference Ref(string id)=>new(new("allocation://"+id),"1",id);
enum ActionKind { MoveFirstA,MoveFirstB,MoveSecondA,MoveSecondB,RefreshA,RefreshB,Pause,Resume,Restart }
record Projection(int Lines,int Dirty,int A,int B,bool Paused)
{
    internal int AtB => (Lines&1)+((Lines>>1)&1);
    public Projection Step(ActionKind action,bool omitOld)
    {
        var next = action switch { ActionKind.MoveFirstA=>Lines&~1, ActionKind.MoveFirstB=>Lines|1,
            ActionKind.MoveSecondA=>Lines&~2, ActionKind.MoveSecondB=>Lines|2,_=>Lines };
        if(next!=Lines) return this with {Lines=next,Dirty=Dirty|(omitOld?(next>Lines?2:1):3)};
        return action switch
        {
            ActionKind.RefreshA when !Paused && (Dirty&1)!=0 => this with {Dirty=Dirty&~1,A=2-AtB},
            ActionKind.RefreshB when !Paused && (Dirty&2)!=0 => this with {Dirty=Dirty&~2,B=AtB},
            ActionKind.Pause=>this with {Paused=true}, ActionKind.Resume=>this with {Paused=false}, _=>this
        };
    }
}
sealed class Interpreter(GraphShapeId shape,bool omitOld) : IScenarioActionInterpreter
{
    public string Identity => "partner-allocation/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),omitOld);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
