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

// The modeled log contains two distinct changes and one duplicate. Version is
// relative to the seeded row. A group processes its next offset in order.
var log = new[] { 0, 0, 1 };
var commands = Enum.GetValues<Command>();
var input = new ExpressionAuthoring().Input<Group>("replica");
var mapping = Ref("replica-observation");
var claim = Claim.Define("broker.once-per-event", "1", Ref("subscriber"), mapping, Ref("source"), Ref("configuration"))
    .AtEveryCommittedState(Ref("consumer-group"), InitialStateSelection.Include)
    .Require(input, ClaimInputRole.State, s => (s.Version == 0 && !s.First && !s.Second) || (s.Version == 1 && s.First != s.Second) || (s.Version == 2 && s.First && s.Second)).Build();
var groups = Simulation.Define<Group>(b => b.Member(s => s.Offset, Gen.Constant(0))
    .Member(s => s.Version, Gen.Constant(0)).Member(s => s.First, Gen.Constant(false))
    .Member(s => s.Second, Gen.Constant(false)).Member(s => s.Committed, Gen.Constant(false)));
var world = Simulation.DefineWorld("broker/world", "1", b => b.Population("groups", 1, groups).Exemplar("replica", "groups", 0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(), rootSeed: 97);
var initial = new Group(0, 0, false, false, false);

(List<Command>? Witness, int States, int Edges) Explore(bool omitClaim)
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
            var next = Step(node.State, command, log, omitClaim);
            List<Command> path = [..node.Path, command];
            var expected = (next.First ? 1 : 0) + (next.Second ? 1 : 0);
            if (next.Version != expected || (next.Offset > 0 && !next.First) || (next.Offset == log.Length && !next.Second))
                return (path, visited.Count, edges);
            if (visited.Add(next)) pending.Enqueue((next, path));
        }
    }
    return (null, visited.Count, edges);
}

async Task<ScenarioAssuranceResult> Simulate(IEnumerable<Command> schedule, bool omitClaim)
{
    var scenario = Simulation.DefineScenario("broker/delivery", "1", manifest, DateTimeOffset.UnixEpoch, b =>
    {
        b.Actor("replica", "replica").Operation<int, bool>("step");
        int i = 0;
        foreach (var command in schedule)
        {
            b.Action($"step-{i}", TimeSpan.FromTicks(i), "replica", "step", (int)command);
            i++;
        }
    });
    var interpreter = new ReplicaInterpreter(groups.OutputShape, (s,c) => Step(s,c,log,omitClaim));
    return await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)), interpreter,
        new(mapping, Ref("single-atomic-database"), Ref(interpreter.Identity), interpreter.Identity, "replica"));
}

var correct = Explore(false);
var broken = Explore(true);
if (correct.Witness != null || broken.Witness == null) throw new Exception("Finite model check failed");
var mutant = await Simulate(broken.Witness, true);
if (mutant.Evaluation.Verdict != ClaimVerdict.Violated) throw new Exception("Missed duplicate-write defect");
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

static Group Step(Group s, Command command, int[] log, bool omitClaim)
{
    if (command == Command.Crash) return s with { Committed = false };
    if (command == Command.Ack) return s.Committed ? s with { Offset = s.Offset + 1, Committed = false } : s;
    if (s.Offset == log.Length || s.Committed) return s;
    var first = log[s.Offset] == 0;
    var duplicate = first ? s.First : s.Second;
    return s with { First = s.First || first, Second = s.Second || !first, Committed = true,
        Version = s.Version + (duplicate && !omitClaim ? 0 : 1) };
}

enum Command { Commit, Ack, Crash }
record Group(int Offset, int Version, bool First, bool Second, bool Committed);
sealed class ReplicaInterpreter(GraphShapeId shape, Func<Group,Command,Group> apply) : IScenarioActionInterpreter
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
