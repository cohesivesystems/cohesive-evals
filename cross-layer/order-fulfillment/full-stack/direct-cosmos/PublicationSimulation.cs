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

// One durable move changes two pages. A crash loses the subscriber's progress
// within the event while preserving published pages and the committed offset.
var commands = Enum.GetValues<Command>();
var input = new ExpressionAuthoring().Input<Group>("publisher");
var mapping = Ref("published-pages");
var claim = Claim.Define("dispatch.pair-before-offset", "1", Ref("subscriber"), mapping, Ref("source"), Ref("configuration"))
    .AtEveryCommittedState(Ref("consumer-group"), InitialStateSelection.Include)
    .Require(input, ClaimInputRole.State, s => s.A <= 1 && s.B <= 1 && (!s.Ack || (s.A == 1 && s.B == 1))).Build();
var groups = Simulation.Define<Group>(b => b
    .Member(s => s.A, Gen.Constant(0)).Member(s => s.B, Gen.Constant(0))
    .Member(s => s.Progress, Gen.Constant(0)).Member(s => s.Ack, Gen.Constant(false)));
var world = Simulation.DefineWorld("warehouse/world", "1", b => b.Population("groups", 1, groups).Exemplar("publisher", "groups", 0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(), rootSeed: 144);
var initial = new Group(0, 0, 0, false);

(List<Command>? Witness, int States, int Edges) Explore(bool earlyCommit)
{
    // Enumerate the reachable graph to a fixed point, including arbitrarily
    // many crashes. Bound a faulty counterexample by stopping on first violation.
    var visited = new HashSet<Group> { initial };
    var pending = new Queue<(Group State, List<Command> Path)>();
    pending.Enqueue((initial, []));
    int edges = 0;
    while (pending.TryDequeue(out var node))
    {
        foreach (var command in commands)
        {
            edges++;
            var next = Step(node.State, command, earlyCommit);
            List<Command> path = [..node.Path, command];
            if (next.A > 1 || next.B > 1 || (next.Ack && (next.A != 1 || next.B != 1)))
                return (path, visited.Count, edges);
            if (visited.Add(next)) pending.Enqueue((next, path));
        }
    }
    return (null, visited.Count, edges);
}

async Task<ScenarioAssuranceResult> Simulate(IEnumerable<Command> schedule, bool earlyCommit)
{
    var scenario = Simulation.DefineScenario("broker/delivery", "1", manifest, DateTimeOffset.UnixEpoch, b =>
    {
        b.Actor("publisher", "publisher").Operation<int, bool>("step");
        int i = 0;
        foreach (var command in schedule)
        {
            b.Action($"step-{i}", TimeSpan.FromTicks(i), "publisher", "step", (int)command);
            i++;
        }
    });
    var interpreter = new PublisherInterpreter(groups.OutputShape, (s,c) => Step(s,c,earlyCommit));
    return await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)), interpreter,
        new(mapping, Ref("individual-document-replacement"), Ref(interpreter.Identity), interpreter.Identity, "publisher"));
}

var correct = Explore(false);
var broken = Explore(true);
if (correct.Witness != null || broken.Witness == null) throw new Exception("Finite model check failed");
var mutant = await Simulate(broken.Witness, true);
if (mutant.Evaluation.Verdict != ClaimVerdict.Violated) throw new Exception("Missed early-offset defect");
for (int seed = 0; seed < 64; seed++)
{
    var random = new Random(seed);
    var schedule = Enumerable.Range(0, 32).Select(_ => commands[random.Next(commands.Length)]).ToArray();
    var run = await Simulate(schedule, false);
    if (run.Evaluation.Verdict != ClaimVerdict.Satisfied) throw new Exception($"Seed {seed}: {run.Evaluation.Verdict}");
}
Console.WriteLine(JsonSerializer.Serialize(new { correct.States, correct.Edges, seeds = 64, actionsPerSeed = 32,
    mutantWitness = broken.Witness.Select(c => c.ToString()), mutantVerdict = mutant.Evaluation.Verdict.ToString() }));

static ClaimReference Ref(string id) => new(new("broker://" + id), "1", id);

static Group Step(Group s, Command command, bool earlyCommit) => command switch
{
    Command.PublishA when s.Progress == 0 => s with { A = 1, Progress = 1 },
    Command.PublishB when s.Progress == 1 => s with { B = 1, Progress = 2 },
    Command.Commit when s.Progress == 2 || (earlyCommit && s.Progress == 1) => s with { Ack = true },
    Command.Crash or Command.Replay => s with { Progress = 0 },
    _ => s
};

enum Command { PublishA, PublishB, Commit, Crash, Replay }
record Group(int A, int B, int Progress, bool Ack);
sealed class PublisherInterpreter(GraphShapeId shape, Func<Group,Command,Group> apply) : IScenarioActionInterpreter
{
    public string Identity => "subscriber-model/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext context, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        var current = context.ActorSnapshot.Observation.Value.Deserialize<Group>()!;
        var next = apply(current, (Command)context.Input.Value!.Value.GetInt32());
        var result = PortableValue.Concrete(context.Operation.Output, ObservationValue.FromBool(true));
        return ValueTask.FromResult(next == current ? ScenarioActionResult.Unchanged(result) :
            new(result, [ScenarioActorStateChange.Replace(context.ActorSnapshot, Observation.Create(shape, ObservationValue.FromObject(next)))]));
    }
}
