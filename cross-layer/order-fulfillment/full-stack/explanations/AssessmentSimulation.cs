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

// A transaction can read one of two committed writer epochs; a duplicate key has one durable winner.
var initial = new Projection(0, -1, -1, -1, -1);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Projection>(b => b.Member(p => p.Live,Gen.Constant(0))
    .Member(p => p.BeginA,Gen.Constant(-1)).Member(p => p.BeginB,Gen.Constant(-1))
    .Member(p => p.StoredStock,Gen.Constant(-1)).Member(p => p.StoredPriority,Gen.Constant(-1)));
var world=Simulation.DefineWorld("assessment","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:124);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("coherent-history","1",Ref("assessment"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>p.StoredStock == p.StoredPriority).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool tornRead)
{
    var scenario = Simulation.DefineScenario("assessment/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,tornRead);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("immutable-capture"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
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
        if (next.StoredStock != next.StoredPriority ||
            (state.StoredStock >= 0 && next.StoredStock != state.StoredStock))
            throw new Exception("Recorded evidence changed or combined incompatible epochs");
        if (state.StoredStock < 0 && action == ActionKind.CommitA && state.BeginA >= 0 && next.StoredStock != state.BeginA)
            throw new Exception("Missing committed decision");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness = new[] { ActionKind.BeginA, ActionKind.SetHigh, ActionKind.CommitA };
if (await Simulate(witness,true) != ClaimVerdict.Violated) throw new Exception("Mixed epoch escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new {states=seen.Count, edges=seen.Count*actions.Length, seeds=64, stepsPerSeed=32,
    detected="captured stock and priority from different commits"}));
static ClaimReference Ref(string id) => new(new("assessment://"+id),"1",id);
enum ActionKind { SetLow,SetHigh,BeginA,BeginB,CommitA,CommitB,Restart }
record Projection(int Live,int BeginA,int BeginB,int StoredStock,int StoredPriority)
{
    public Projection Step(ActionKind action,bool tornRead) => action switch
    {
        ActionKind.SetLow => this with { Live=0 }, ActionKind.SetHigh => this with { Live=1 },
        ActionKind.BeginA => this with {BeginA=Live}, ActionKind.BeginB => this with {BeginB=Live},
        ActionKind.CommitA when BeginA>=0 && StoredStock<0 => this with {StoredStock=BeginA,StoredPriority=tornRead?Live:BeginA,BeginA=-1},
        ActionKind.CommitB when BeginB>=0 && StoredStock<0 => this with {StoredStock=BeginB,StoredPriority=tornRead?Live:BeginB,BeginB=-1},
        ActionKind.Restart => this with {BeginA=-1,BeginB=-1},
        _ => this
    };
}
sealed class Interpreter(GraphShapeId shape,bool tornRead) : IScenarioActionInterpreter
{
    public string Identity => "partner-assessment/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),tornRead);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
