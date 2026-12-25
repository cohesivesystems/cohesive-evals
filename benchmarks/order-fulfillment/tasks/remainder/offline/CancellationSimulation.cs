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

// Model the deferred commit boundary separately from a successful command response.
var actions = Enum.GetValues<ActionKind>();
var initial = new Ledger(1, 2, 0, 7, false);
var population = Simulation.Define<Ledger>(b => b.Member(s => s.Shipped, Gen.Constant(1))
    .Member(s => s.Outstanding, Gen.Constant(2)).Member(s => s.Cancelled, Gen.Constant(0))
    .Member(s => s.Stock, Gen.Constant(7)).Member(s => s.Prepared, Gen.Constant(false)));
var world = Simulation.DefineWorld("remainder", "1", b => b.Population("orders", 1, population).Exemplar("legacy", "orders", 0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(), rootSeed: 102);
var input = new ExpressionAuthoring().Input<Ledger>("ledger");
var claim = Claim.Define("conservation", "1", Ref("order"), Ref("ledger"), Ref("source"), Ref("config"))
    .AtEveryCommittedState(Ref("legacy"), InitialStateSelection.Include)
    .Require(input, ClaimInputRole.State, s => (s.Shipped == 1 && s.Outstanding == 2 && s.Cancelled == 0 && s.Stock == 7) ||
        (s.Shipped == 2 && s.Outstanding == 1 && s.Cancelled == 0 && s.Stock == 7) ||
        (s.Shipped == 1 && s.Outstanding == 0 && s.Cancelled == 2 && s.Stock == 9) ||
        (s.Shipped == 2 && s.Outstanding == 0 && s.Cancelled == 1 && s.Stock == 8))
    .Build();

async Task<ClaimVerdict> Run(IEnumerable<ActionKind> schedule, bool split)
{
    var scenario = Simulation.DefineScenario("remainder/schedule", "1", manifest, DateTimeOffset.UnixEpoch, b =>
    {
        b.Actor("order", "legacy").Operation<int, bool>("step");
        int index = 0;
        foreach (var action in schedule)
        {
            b.Action($"step-{index}", TimeSpan.FromTicks(index), "order", "step", (int)action);
            index++;
        }
    });
    var interpreter = new Interpreter(population.OutputShape, split);
    var snapshot = ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario));
    var result = await ScenarioAssurance.ExecuteAsync(claim, snapshot, interpreter,
        new(Ref("ledger"), Ref("atomic-credit"), Ref(interpreter.Identity), interpreter.Identity, "order"));
    return result.Evaluation.Verdict;
}

var seen = new HashSet<Ledger> { initial };
var pending = new Queue<Ledger>();
pending.Enqueue(initial);
while (pending.TryDequeue(out var state))
{
    foreach (var action in actions)
    {
        var next = state.Step(action, false);
        if (next.Shipped + next.Outstanding + next.Cancelled != 3 || next.Stock != 7 + next.Cancelled)
            throw new InvalidOperationException($"Conservation failed after {action} at {state}");
        if (seen.Add(next)) pending.Enqueue(next);
    }
}
for (int seed = 0; seed < 64; seed++)
{
    var random = new Random(seed);
    if (await Run(Enumerable.Range(0, 32).Select(_ => actions[random.Next(actions.Length)]), false) != ClaimVerdict.Satisfied)
        throw new InvalidOperationException($"Deterministic schedule {seed} violated conservation");
}
var witness = new[] { ActionKind.BeginCancellation, ActionKind.Commit };
if (await Run(witness, true) != ClaimVerdict.Violated) throw new InvalidOperationException("Split credit survived");
Console.WriteLine(JsonSerializer.Serialize(new { states = seen.Count, edges = seen.Count * actions.Length, seeds = 64,
    stepsPerSeed = 32, splitCreditWitness = witness.Select(a => a.ToString()) }));
static ClaimReference Ref(string id) => new(new("remainder://" + id), "1", id);

enum ActionKind { ShipOne, BeginCancellation, Commit, Crash }
record Ledger(int Shipped, int Outstanding, int Cancelled, int Stock, bool Prepared)
{
    public Ledger Step(ActionKind action, bool split) => action switch
    {
        ActionKind.ShipOne when !Prepared && Outstanding == 2 => this with { Shipped = Shipped + 1, Outstanding = 1 },
        ActionKind.BeginCancellation when Outstanding > 0 => this with { Prepared = true },
        ActionKind.Commit when Prepared => this with { Outstanding = 0, Cancelled = Outstanding,
            Stock = split ? Stock : Stock + Outstanding, Prepared = false },
        ActionKind.Crash => this with { Prepared = false },
        _ => this
    };
}
sealed class Interpreter(GraphShapeId shape, bool split) : IScenarioActionInterpreter
{
    public string Identity => "remainder-model/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext context, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old = context.ActorSnapshot.Observation.Value.Deserialize<Ledger>()!;
        var next = old.Step((ActionKind)context.Input.Value!.Value.GetInt32(), split);
        var output = PortableValue.Concrete(context.Operation.Output, ObservationValue.FromBool(true));
        return ValueTask.FromResult(next == old ? ScenarioActionResult.Unchanged(output) :
            new(output, [ScenarioActorStateChange.Replace(context.ActorSnapshot, Observation.Create(shape, ObservationValue.FromObject(next)))]));
    }
}
