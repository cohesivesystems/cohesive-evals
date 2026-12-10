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

// Two supervisors can independently propose the same pair. A writer can invalidate either proposal.
var initial = new Projection(0, -1, -1, 0, 0);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Projection>(b => b.Member(p => p.Revision, Gen.Constant(0))
    .Member(p => p.FirstProposal, Gen.Constant(-1)).Member(p => p.SecondProposal, Gen.Constant(-1))
    .Member(p => p.LeftOwner, Gen.Constant(0)).Member(p => p.RightOwner, Gen.Constant(0)));
var world=Simulation.DefineWorld("picking","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:120);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("atomic-assignment","1",Ref("picking"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>p.LeftOwner == p.RightOwner).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool partialWrite)
{
    var scenario = Simulation.DefineScenario("approval/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,partialWrite);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("approval-commit"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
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
        if (next.LeftOwner != next.RightOwner || state.LeftOwner != 0 && next.LeftOwner != state.LeftOwner)
            throw new Exception("Assignment was split or overwritten");
        int proposal = action == ActionKind.ApproveOne ? state.FirstProposal : state.SecondProposal;
        if (state.LeftOwner == 0 && next.LeftOwner != 0 && proposal != state.Revision)
            throw new Exception("A stale proposal was approved");
        if (state.LeftOwner == 0 && action is (ActionKind.ApproveOne or ActionKind.ApproveTwo)
            && proposal == state.Revision && next.LeftOwner == 0)
            throw new Exception("A valid proposal was skipped");
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness = new[] { ActionKind.ProposeOne, ActionKind.ApproveOne };
if (await Simulate(witness, true) != ClaimVerdict.Violated) throw new Exception("Partial write escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new { states = seen.Count, edges = seen.Count * actions.Length,
    seeds = 64, stepsPerSeed = 32, detected = "only the first assignment committed" }));
static ClaimReference Ref(string id) => new(new("picking://" + id), "1", id);
enum ActionKind { ProposeOne, ProposeTwo, Revise, ApproveOne, ApproveTwo, Restart }
record Projection(int Revision, int FirstProposal, int SecondProposal, int LeftOwner, int RightOwner)
{
    public Projection Step(ActionKind action, bool partialWrite) => action switch
    {
        ActionKind.ProposeOne when FirstProposal < 0 => this with { FirstProposal = Revision },
        ActionKind.ProposeTwo when SecondProposal < 0 => this with { SecondProposal = Revision },
        ActionKind.Revise => this with { Revision = Math.Min(2, Revision + 1) },
        ActionKind.ApproveOne when LeftOwner == 0 && FirstProposal == Revision =>
            this with { LeftOwner = 1, RightOwner = partialWrite ? 0 : 1 },
        ActionKind.ApproveTwo when LeftOwner == 0 && SecondProposal == Revision =>
            this with { LeftOwner = 2, RightOwner = partialWrite ? 0 : 2 },
        _ => this
    };
}
sealed class Interpreter(GraphShapeId shape,bool partialWrite) : IScenarioActionInterpreter
{
    public string Identity => "atomic-picking/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),partialWrite);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
