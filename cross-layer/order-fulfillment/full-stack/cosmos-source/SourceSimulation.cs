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

// Two partitions commit their first change independently. Delivery and acknowledgement
// can interleave across partitions, including a crash after durable application.
var commands = Enum.GetValues<Command>();
var input = new ExpressionAuthoring().Input<Group>("replica");
var mapping = Ref("replica-observation");
var claim = Claim.Define("cosmos.partition-local-application", "1", Ref("subscriber"), mapping, Ref("source"), Ref("configuration"))
    .AtEveryCommittedState(Ref("consumer-group"), InitialStateSelection.Include)
    .Require(input, ClaimInputRole.State, s => s.LowVersion == (s.LowApplied ? 1 : 0) && s.HighVersion == (s.HighApplied ? 1 : 0)
        && (!s.LowAck || s.LowApplied) && (!s.HighAck || s.HighApplied)
        && (!s.LowApplied || s.LowCommitted) && (!s.HighApplied || s.HighCommitted)).Build();
var groups = Simulation.Define<Group>(b => b
    .Member(s => s.LowCommitted, Gen.Constant(false))
    .Member(s => s.HighCommitted, Gen.Constant(false))
    .Member(s => s.LowApplied, Gen.Constant(false))
    .Member(s => s.HighApplied, Gen.Constant(false))
    .Member(s => s.LowAck, Gen.Constant(false))
    .Member(s => s.HighAck, Gen.Constant(false))
    .Member(s => s.LowVersion, Gen.Constant(0))
    .Member(s => s.HighVersion, Gen.Constant(0)));
var world = Simulation.DefineWorld("broker/world", "1", b => b.Population("groups", 1, groups).Exemplar("replica", "groups", 0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(), rootSeed: 142);
var initial = new Group(false, false, false, false, false, false, 0, 0);

(List<Command>? Witness, int States, int Edges) Explore(bool globalWatermark)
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
            var next = Step(node.State, command, globalWatermark);
            List<Command> path = [..node.Path, command];
            if (next.LowVersion != (next.LowApplied ? 1 : 0) || next.HighVersion != (next.HighApplied ? 1 : 0)
                || (next.LowAck && !next.LowApplied) || (next.HighAck && !next.HighApplied)
                || (next.LowApplied && !next.LowCommitted) || (next.HighApplied && !next.HighCommitted))
                return (path, visited.Count, edges);
            if (visited.Add(next)) pending.Enqueue((next, path));
        }
    }
    return (null, visited.Count, edges);
}

async Task<ScenarioAssuranceResult> Simulate(IEnumerable<Command> schedule, bool globalWatermark)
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
    var interpreter = new ReplicaInterpreter(groups.OutputShape, (s,c) => Step(s,c,globalWatermark));
    return await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)), interpreter,
        new(mapping, Ref("single-atomic-database"), Ref(interpreter.Identity), interpreter.Identity, "replica"));
}

var correct = Explore(false);
var broken = Explore(true);
if (correct.Witness != null || broken.Witness == null) throw new Exception("Finite model check failed");
var mutant = await Simulate(broken.Witness, true);
if (mutant.Evaluation.Verdict != ClaimVerdict.Violated) throw new Exception("Missed cross-partition watermark defect");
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

static Group Step(Group s, Command command, bool globalWatermark) => command switch
{
    Command.CommitLow => s with { LowCommitted = true },
    Command.CommitHigh => s with { HighCommitted = true },
    Command.DeliverLow when s.LowCommitted && !s.LowApplied && !(globalWatermark && s.HighApplied)
        => s with { LowApplied = true, LowVersion = s.LowVersion + 1 },
    Command.DeliverHigh when s.HighCommitted && !s.HighApplied
        => s with { HighApplied = true, HighVersion = s.HighVersion + 1 },
    Command.AckLow when s.LowApplied || (globalWatermark && s.HighApplied && s.LowCommitted)
        => s with { LowAck = true },
    Command.AckHigh when s.HighApplied => s with { HighAck = true },
    // Aborted or stale source writes never enter the feed. Crash preserves all durable state.
    _ => s
};

enum Command { CommitLow, CommitHigh, DeliverLow, DeliverHigh, AckLow, AckHigh, Abort, StaleWrite, Crash }
record Group(bool LowCommitted, bool HighCommitted, bool LowApplied, bool HighApplied,
    bool LowAck, bool HighAck, int LowVersion, int HighVersion);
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
