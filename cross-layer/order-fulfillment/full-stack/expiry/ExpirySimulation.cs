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

// One reservation can be replaced once, then its replacement expires with a no-stock disposition.
var initial = new Projection(1, 0, 0, 0);
var actions = Enum.GetValues<ActionKind>();
var population = Simulation.Define<Projection>(b => b.Member(p => p.Revision, Gen.Constant(1))
    .Member(p => p.Pending, Gen.Constant(0)).Member(p => p.Partner, Gen.Constant(0)).Member(p => p.Reviews, Gen.Constant(0)));
var world=Simulation.DefineWorld("expiry","1",b=>b.Population("orders",1,population).Exemplar("B","orders",0));
var manifest=WorldArtifactManifest.FromWorld(world.Compile(),rootSeed:122);
var input=new ExpressionAuthoring().Input<Projection>("revision");
var claim=Claim.Define("stable-replacement","1",Ref("expiry"),Ref("ledger"),Ref("source"),Ref("config"))
    .AtEveryCommittedState(Ref("B"),InitialStateSelection.Include).Require(input,ClaimInputRole.State,p=>p.Revision >= 1 && p.Revision <= 3 && p.Reviews <= 1 && (p.Pending == 0 || p.Pending == p.Revision)).Build();
async Task<ClaimVerdict> Simulate(IEnumerable<ActionKind> schedule, bool acceptStale)
{
    var scenario = Simulation.DefineScenario("expiry/schedule","1",manifest,DateTimeOffset.UnixEpoch,b =>
    {
        b.Actor("fulfillment","B").Operation<int,bool>("event");
        int i=0;
        foreach (var action in schedule)
        {
            b.Action($"event-{i}", TimeSpan.FromTicks(i), "fulfillment", "event", (int)action);
            i++;
        }
    });
    var runtime = new Interpreter(population.OutputShape,acceptStale);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)),runtime,
        new(Ref("ledger"),Ref("replacement-fence"),Ref(runtime.Identity),runtime.Identity,"fulfillment"));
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
        if (next.Revision < state.Revision || next.Revision > 3 || next.Reviews > 1 ||
            next.Pending != 0 && next.Pending != next.Revision || (next.Reviews == 1) != (next.Revision == 3))
            throw new Exception("The persisted state no longer matches the current incident");
        if (state.Pending != 0)
        {
            var recovered = state.Step(ActionKind.Restart, false).Step(ActionKind.PartnerCommit, false).Step(ActionKind.Record, false);
            if (recovered.Revision != state.Revision + 1 || recovered.Pending != 0)
                throw new Exception("A pending expiry did not converge after recovery");
        }
        if(seen.Add(next)) queue.Enqueue(next);
    }
}
for(int seed=0;seed<64;seed++)
{
    var rng=new Random(seed);
    if(await Simulate(Enumerable.Range(0,32).Select(_=>actions[rng.Next(actions.Length)]),false)!=ClaimVerdict.Satisfied)
        throw new Exception($"Seed {seed} failed");
}
var witness = new[] { ActionKind.ExpireOriginal, ActionKind.PartnerCommit, ActionKind.Record, ActionKind.ExpireOriginal };
if (await Simulate(witness, true) != ClaimVerdict.Violated) throw new Exception("Stale expiry escaped detection");
Console.WriteLine(JsonSerializer.Serialize(new {states=seen.Count,edges=seen.Count*actions.Length,seeds=64,stepsPerSeed=32,
    detected="obsolete notice reopened a replaced reservation"}));
static ClaimReference Ref(string id) => new(new("expiry://"+id),"1",id);
enum ActionKind { ExpireOriginal, ExpireReplacement, PartnerCommit, Record, Restart }
record Projection(int Revision, int Pending, int Partner, int Reviews)
{
    public Projection Step(ActionKind action, bool acceptStale) => action switch
    {
        ActionKind.ExpireOriginal when Revision == 1 || acceptStale => this with { Pending=1 },
        ActionKind.ExpireReplacement when Revision == 2 => this with { Pending=2 },
        ActionKind.PartnerCommit when Pending != 0 => this with { Partner=Math.Max(Partner,Pending) },
        ActionKind.Record when Pending != 0 && Partner == Pending =>
            this with { Revision=Pending+1, Pending=0, Reviews=Pending==2?1:0 },
        _ => this
    };
}
sealed class Interpreter(GraphShapeId shape,bool acceptStale) : IScenarioActionInterpreter
{
    public string Identity => "partner-expiry/v1";
    public ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx,CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        var old=ctx.ActorSnapshot.Observation.Value.Deserialize<Projection>()!;
        var next=old.Step((ActionKind)ctx.Input.Value!.Value.GetInt32(),acceptStale);
        var output=PortableValue.Concrete(ctx.Operation.Output,ObservationValue.FromBool(true));
        return ValueTask.FromResult(next==old?ScenarioActionResult.Unchanged(output):
            new(output,[ScenarioActorStateChange.Replace(ctx.ActorSnapshot,Observation.Create(shape,ObservationValue.FromObject(next)))]));
    }
}
