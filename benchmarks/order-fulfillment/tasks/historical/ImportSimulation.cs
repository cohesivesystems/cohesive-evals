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

var actions = Enum.GetValues<Work>();
var initial = new Import(0, 0, 0, false, false);
var population = Simulation.Define<Import>(b => b.Member(s => s.Progress, Gen.Constant(0))
    .Member(s => s.Assignments, Gen.Constant(0)).Member(s => s.Lines, Gen.Constant(0))
    .Member(s => s.Paused, Gen.Constant(false)).Member(s => s.Claimed, Gen.Constant(false)));
var world = Simulation.DefineWorld("history", "1", b => b.Population("jobs", 1, population).Exemplar("archive", "jobs", 0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(), rootSeed: 106);
var input = new ExpressionAuthoring().Input<Import>("ledger");
var claim = Claim.Define("atomic-ticket", "1", Ref("import"), Ref("ledger"), Ref("source"), Ref("config"))
    .AtEveryCommittedState(Ref("archive"), InitialStateSelection.Include)
    .Require(input, ClaimInputRole.State, s => s.Progress == s.Assignments && s.Assignments == s.Lines
        && s.Progress >= 0 && s.Progress <= 3 && (!s.Paused || !s.Claimed)).Build();

async Task<ClaimVerdict> Run(IEnumerable<Work> schedule, bool split)
{
    var scenario = Simulation.DefineScenario("history/control", "1", manifest, DateTimeOffset.UnixEpoch, b =>
    {
        b.Actor("job", "archive").Operation<int, bool>("step");
        int index = 0;
        foreach (var action in schedule)
        {
            b.Action($"step-{index}", TimeSpan.FromTicks(index), "job", "step", (int)action);
            index++;
        }
    });
    var interpreter = new Interpreter(population.OutputShape, split);
    var snapshot = ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario));
    return (await ScenarioAssurance.ExecuteAsync(claim, snapshot, interpreter,
        new(Ref("ledger"), Ref("atomic-commit"), Ref(interpreter.Identity), interpreter.Identity, "job"))).Evaluation.Verdict;
}

var seen = new HashSet<Import> { initial };
var pending = new Queue<Import>();
pending.Enqueue(initial);
while (pending.TryDequeue(out var state))
{
    foreach (var action in actions)
    {
        var next = state.Step(action, false);
        if (next.Progress != next.Assignments || next.Lines != next.Assignments ||
            next.Progress < state.Progress || next.Progress > 3 || (state.Paused && next.Progress != state.Progress))
            throw new InvalidOperationException($"Invalid committed state {next}");
        if (seen.Add(next)) pending.Enqueue(next);
    }
}
for (int seed = 0; seed < 64; seed++)
{
    var random = new Random(seed);
    if (await Run(Enumerable.Range(0,32).Select(_ => actions[random.Next(actions.Length)]),false) != ClaimVerdict.Satisfied)
        throw new InvalidOperationException($"Violation at seed {seed}");
}
var witness = new[] { Work.Acquire, Work.Commit };
if (await Run(witness,true) != ClaimVerdict.Violated) throw new InvalidOperationException("Missing line escaped the claim");
Console.WriteLine(JsonSerializer.Serialize(new { states = seen.Count, edges = seen.Count*actions.Length, seeds = 64,
    stepsPerSeed = 32, splitCommitWitness = witness.Select(x => x.ToString()) }));
static ClaimReference Ref(string id) => new(new("history://" + id), "1", id);

enum Work { Acquire, Commit, Pause, Resume, Crash }
record Import(int Progress, int Assignments, int Lines, bool Paused, bool Claimed)
{
    public Import Step(Work action, bool split) => action switch
    {
        Work.Acquire when !Paused && Progress < 3 => this with { Claimed=true },
        Work.Commit when Claimed => this with { Progress=Progress+1, Assignments=Assignments+1, Lines=split?Lines:Lines+1, Claimed=false },
        Work.Crash => this with { Claimed=false },
        Work.Pause when !Claimed => this with { Paused=true },
        Work.Resume => this with { Paused=false },
        _ => this
    };
}
sealed class Interpreter(GraphShapeId shape, bool split) : IScenarioActionInterpreter
{
    public string Identity => "history-atomic-import/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext context, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old = context.ActorSnapshot.Observation.Value.Deserialize<Import>()!;
        var next = old.Step((Work)context.Input.Value!.Value.GetInt32(),split);
        var output = PortableValue.Concrete(context.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next == old ? ScenarioActionResult.Unchanged(output) :
            new(output,[ScenarioActorStateChange.Replace(context.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
