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

// One approved order. Stage 0 is untouched, 1 is capture, 2 is refund.
// Separate acknowledged requests, durable app intent, processor facts and volatile replies.
var initial = new Settlement(0, 0, 0, 0, 0, false, false);
var actions = Enum.GetValues<Step>();
var population = Simulation.Define<Settlement>(b => b
    .Member(p => p.Acknowledged, Gen.Constant(0))
    .Member(p => p.Intent, Gen.Constant(0))
    .Member(p => p.External, Gen.Constant(0))
    .Member(p => p.Local, Gen.Constant(0))
    .Member(p => p.Reply, Gen.Constant(0))
    .Member(p => p.Offline, Gen.Constant(false))
    .Member(p => p.Duplicate, Gen.Constant(false)));
var world = Simulation.DefineWorld("settlement", "1", b =>
    b.Population("orders", 1, population).Exemplar("order", "orders", 0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(), rootSeed: 192);
var input = new ExpressionAuthoring().Input<Settlement>("settlement");
var claim = Claim.Define("one-settlement", "1", Ref("payment"), Ref("ledger"), Ref("source"), Ref("config"))
    .AtEveryCommittedState(Ref("order"), InitialStateSelection.Include)
    .Require(input, ClaimInputRole.State, p => !p.Duplicate && p.Acknowledged == p.Intent
        && p.Local <= p.External && p.External <= p.Intent && (p.External != 2 || p.Local >= 1)).Build();

async Task<ClaimVerdict> Check(IEnumerable<Step> schedule, Defect defect = Defect.None)
{
    var scenario = Simulation.DefineScenario("settlement/schedule", "1", manifest, DateTimeOffset.UnixEpoch, b =>
    {
        b.Actor("fulfillment", "order").Operation<int, bool>("event");
        var i = 0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape, defect);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)), runtime,
        new(Ref("ledger"), Ref("intent"), Ref(runtime.Identity), runtime.Identity, "fulfillment"));
    return result.Evaluation.Verdict;
}

// Explore the finite graph to a fixed point. From every reachable state check a recovery
// path after the provider comes back. This assumes fair dispatch and eventual availability.
var seen = new HashSet<Settlement> { initial };
var queue = new Queue<Settlement>();
queue.Enqueue(initial);
while (queue.TryDequeue(out var state))
{
    foreach (var action in actions)
    {
        var next = state.Apply(action);
        if (next.Duplicate || next.Intent != next.Acknowledged || next.Acknowledged < state.Acknowledged
            || next.External < state.External || next.Local < state.Local || next.Local > next.External
            || next.External > next.Intent || next.External > state.Local + 1)
            throw new Exception($"Unsafe {action} from {state}");
        var restored = next.Apply(Step.Restart).Apply(Step.Online);
        for (var i = 0; i < 2; i++)
            restored = restored.Apply(Step.Deliver).Apply(Step.Record);
        if (restored.Local != next.Acknowledged || restored.External != next.Acknowledged)
            throw new Exception($"No recovery from {next}");
        if (seen.Add(next))
            queue.Enqueue(next);
    }
}
for (var seed = 0; seed < 64; seed++)
{
    var rng = new Random(seed);
    if (await Check(Enumerable.Range(0, 32).Select(_ => actions[rng.Next(actions.Length)])) != ClaimVerdict.Satisfied)
        throw new Exception($"Unexpected violation in schedule {seed}");
}

Step[] lost = [Step.Capture, Step.LoseReply, Step.Refund, Step.Restart, Step.Online, Step.Deliver,
    Step.Record, Step.LoseReply, Step.Restart, Step.Online, Step.Deliver, Step.Record];
if (await Check(lost) != ClaimVerdict.Satisfied)
    throw new Exception("Valid double recovery failed");
var defects = new[] { Defect.ForgetRefund, Defect.ChangeKey, Defect.PrematureRefund };
foreach (var defect in defects)
    if (await Check(lost, defect) != ClaimVerdict.Violated)
        throw new Exception($"Undetected {defect}");
Console.WriteLine(JsonSerializer.Serialize(new
{
    states = seen.Count, edges = seen.Count * actions.Length, seeds = 64, stepsPerSeed = 32,
    detected = defects.Select(d => d.ToString())
}));

static ClaimReference Ref(string id) => new(new("settlement://" + id), "1", id);
enum Step { Capture, Refund, Deliver, LoseReply, Record, Restart, Offline, Online }
enum Defect { None, ForgetRefund, ChangeKey, PrematureRefund }

sealed record Settlement(int Acknowledged, int Intent, int External, int Local, int Reply, bool Offline, bool Duplicate)
{
    public Settlement Apply(Step step, Defect defect = Defect.None) => step switch
    {
        Step.Capture when Intent == 0 => this with { Intent = 1, Acknowledged = 1 },
        Step.Refund when Intent == 1 => this with { Intent = 2, Acknowledged = 2 },
        Step.Restart => this with
        {
            Reply = 0,
            Intent = defect == Defect.ForgetRefund && Local == 0 && Intent == 2 ? 1 : Intent
        },
        Step.Offline => this with { Offline = true },
        Step.Online => this with { Offline = false },
        Step.Deliver or Step.LoseReply when !Offline && Local < Intent => this with
        {
            External = defect == Defect.PrematureRefund ? Intent : Local + 1,
            Duplicate = Duplicate || defect == Defect.ChangeKey && External > Local,
            Reply = step == Step.LoseReply ? 0 : Local + 1,
            Offline = step == Step.LoseReply
        },
        Step.Record when Reply != 0 => this with { Local = Reply, Reply = 0 },
        _ => this
    };
}

sealed class Interpreter(GraphShapeId shape, Defect defect) : IScenarioActionInterpreter
{
    public string Identity => $"settlement/v1/{defect}";

    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old = ctx.ActorSnapshot.Observation.Value.Deserialize<Settlement>()!;
        var next = old.Apply((Step)ctx.Input.Value!.Value.GetInt32(), defect);
        var output = PortableValue.Concrete(ctx.Operation.Output, ObservationValue.FromBool(true));
        return ValueTask.FromResult(next == old ? ScenarioActionResult.Unchanged(output) :
            new(output, [ScenarioActorStateChange.Replace(ctx.ActorSnapshot,
                Observation.Create(shape, ObservationValue.FromObject(next)))]));
    }
}
