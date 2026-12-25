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

// One location, three successive source revisions and one publisher.
// PostgreSQL's dirty-row lock serializes a writer against a claimed key.
var initial = new Page(0,-1,true,false,false,false);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Page>(b => b.Member(p => p.Source,Gen.Constant(0))
    .Member(p => p.Target,Gen.Constant(-1)).Member(p => p.Dirty,Gen.Constant(true))
    .Member(p => p.Claimed,Gen.Constant(false)).Member(p => p.Written,Gen.Constant(false))
    .Member(p => p.Active,Gen.Constant(false)));
var world = Simulation.DefineWorld("cutover", "1", b => b.Population("pages",1,population).Exemplar("B","pages",0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:108);
var input = new ExpressionAuthoring().Input<Page>("page");
var claim = Claim.Define("published-or-retryable","1",Ref("cutover"),Ref("page"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"), InitialStateSelection.Include)
    .Require(input,ClaimInputRole.State,p => (p.Dirty || p.Source == p.Target) && (!p.Active || p.Target >= 0)).Build();

async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool loseClaim)
{
    var scenario = Simulation.DefineScenario("cutover/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("publisher","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "publisher", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,loseClaim);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("page"),Ref("atomic-claim"),Ref(runtime.Identity),runtime.Identity,"publisher"));
    return result.Evaluation.Verdict;
}
var seen=new HashSet<Page>{initial};
var pending=new Queue<Page>();
pending.Enqueue(initial);
while (pending.TryDequeue(out var state))
{
    foreach (var op in actions)
    {
        var next=state.Step(op,false);
        if ((!next.Dirty && next.Source != next.Target) || next.Target<state.Target ||
            (!state.Active && next.Active && (next.Dirty || next.Target!=next.Source)))
            throw new InvalidOperationException($"Invalid cut or lost key after {op} from {state}");
        if (seen.Add(next)) pending.Enqueue(next);
    }
}
for (int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if (await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new InvalidOperationException($"Schedule {seed} lost a page");
}
var witness=new[]{ActionKind.Claim,ActionKind.Crash};
if (await Simulate(witness,true)!=ClaimVerdict.Violated) throw new InvalidOperationException("Lost claim escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new{states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    lostClaimWitness=witness.Select(x=>x.ToString())}));
static ClaimReference Ref(string id) => new(new("cutover://"+id),"1",id);

enum ActionKind { Change, Claim, Replace, Acknowledge, Crash, Promote }
record Page(int Source,int Target,bool Dirty,bool Claimed,bool Written,bool Active)
{
    public Page Step(ActionKind op,bool loseClaim) => op switch
    {
        ActionKind.Change when !Claimed && Source<2 => this with { Source=Source+1,Dirty=true },
        ActionKind.Claim when Dirty => this with { Claimed=true },
        ActionKind.Replace when Claimed => this with { Target=Source,Written=true },
        ActionKind.Acknowledge when Written => this with { Claimed=false,Written=false,Dirty=false },
        ActionKind.Crash => this with { Dirty=Dirty && !(loseClaim && Claimed),Claimed=false,Written=false },
        ActionKind.Promote when !Dirty && Target==Source => this with { Active=true },
        _ => this
    };
}
sealed class Interpreter(GraphShapeId shape,bool loseClaim) : IScenarioActionInterpreter
{
    public string Identity => "external-publication/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Page>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),loseClaim);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
