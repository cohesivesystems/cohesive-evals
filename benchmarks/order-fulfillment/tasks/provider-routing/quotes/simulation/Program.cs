using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Cohesive.Assurance;
using Cohesive.Authoring;
using Cohesive.Execution;
using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Simulation;
using Cohesive.Simulation.Artifacts;
using Cohesive.Simulation.Assurance;
using Cohesive.Simulation.Generation;
using Cohesive.Simulation.Scenarios;
using Fulfillment.Application;
using Step = Cohesive.Integrations.Authoring.ProviderFallbackStep<string>;

var population = Simulation.Define<Evidence>(b => b.Member(p => p.Replies, Gen.Constant(0))
    .Member(p => p.Lookups, Gen.Constant(0)).Member(p => p.InOrder, Gen.Constant(true)));
var world = Simulation.DefineWorld("offers", "1", b => b.Population("orders", 1, population).Exemplar("order", "orders", 0));
var manifest = WorldArtifactManifest.FromWorld(world.Compile(), rootSeed: 5);
var input = new ExpressionAuthoring().Input<Evidence>("observed");
var claim = Claim.Define("ranked-lookups", "1", Ref("policy"), Ref("ledger"), Ref("source"), Ref("config"))
    .AtEveryCommittedState(Ref("order"), InitialStateSelection.Include)
    .Require(input, ClaimInputRole.State, e => e.InOrder && (e.Lookups == 0 || e.Replies == 3)).Build();

// Warehouse priority is N,S,W with W preferred. Expected order is supplied independently.
int schedules = 0;
foreach (var arrivals in new[] { "NSW", "NWS", "SNW", "SWN", "WNS", "WSN" })
{
    await Check(arrivals, [80, 40, 10], "WSN");
    await Check(arrivals, [20, 20, 20], "WNS");
    await Check(arrivals, [10, 10, 50], "NSW");
    schedules += 3;
}
await Check("WSN", [80, 40, 10], "WSN", early: true);
Console.WriteLine(JsonSerializer.Serialize(new { schedules, lookupsPerSchedule = 3, detected = "premature lookup" }));

async Task Check(string arrivals, int[] prices, string expected, bool early = false)
{
    var scenario = Simulation.DefineScenario("quote/arrival", "1", manifest, DateTimeOffset.UnixEpoch, b =>
    {
        b.Actor("worker", "order").Operation<int, bool>("step");
        int tick = 0;
        foreach (var action in arrivals + "---")
        {
            b.Action($"step-{tick}", TimeSpan.FromTicks(tick), "worker", "step", (int)action);
            tick++;
        }
    });
    var runtime = new Worker(population.OutputShape, prices, expected, early);
    var result = await ScenarioAssurance.ExecuteAsync(claim,
        ScenarioWorldSnapshot.FromCoreWorld(ScenarioDefinitionDocument.FromDefinition(scenario)), runtime,
        new(Ref("ledger"), Ref("delivery"), Ref(runtime.Identity), runtime.Identity, "worker"));
    if (result.Evaluation.Verdict != (early ? ClaimVerdict.Violated : ClaimVerdict.Satisfied) || (!early && !runtime.Complete))
        throw new Exception($"Unexpected result for {arrivals} and {expected}");
}

static ClaimReference Ref(string id) => new(new("quote://" + id), "1", id);

record Evidence(int Replies, int Lookups, bool InOrder);

sealed class Worker(GraphShapeId shape, int[] prices, string expected, bool early) : IScenarioActionInterpreter
{
    const string Accounts = "NSW";
    readonly TaskCompletionSource<PartnerQuote>[] responses = [new(), new(), new()];
    readonly List<char> calls = [];
    readonly List<char> premature = [];
    Task<Step>? pending;
    string? checkpoint;
    int observations;
    int replies;
    public bool Complete { get; private set; }
    public string Identity => "quoted-reservation/v1";

    public async ValueTask<ScenarioActionResult> ExecuteAsync(ScenarioActionContext ctx, CancellationToken ct)
    {
        var action = (char)ctx.Input.Value!.Value.GetInt32();
        if (action != '-')
        {
            pending ??= Advance(ct);
            var index = Accounts.IndexOf(action);
            responses[index].SetResult(new("order", prices[index]));
            // Negative control contacts the first responder before the other offers arrive.
            if (early && replies == 0)
            {
                using var offender = new HttpClient(new Ledger(premature));
                using var lookup = await offender.GetAsync($"https://provider.test/{action}/lookup/key", ct);
            }
            if (++replies == 3) checkpoint = ((Step.Continue)await pending).Checkpoint;
            else if (pending.IsCompleted) throw new Exception("Selected before all responses");
        }
        else
        {
            // Rebuild the bindings on each step. Only committed progress should be needed.
            var result = await Advance(ct);
            if (result is Step.Continue more) checkpoint = more.Checkpoint;
            else Complete = ((Step.Complete)result).Decision == expected[2].ToString() && calls.Count == 3;
        }
        var observed = new Evidence(replies, calls.Count + premature.Count,
            observations == 3 && expected.StartsWith(new string(calls.ToArray()), StringComparison.Ordinal));
        var output = PortableValue.Concrete(ctx.Operation.Output, ObservationValue.FromBool(true));
        return new(output, [ScenarioActorStateChange.Replace(ctx.ActorSnapshot,
            Observation.Create(shape, ObservationValue.FromObject(observed)))]);
    }

    async Task<Step> Advance(CancellationToken ct)
    {
        var model = new PartnerInventory();
        using var client = new HttpClient(new Ledger(calls)) { BaseAddress = new("https://provider.test/") };
        var providers = new RequestProviders<PartnerIntent, ProviderDecision<PartnerReceipt, Refusal>>(
            Accounts.Select(name => (name.ToString(), "v1", model.Reserve.BindIdempotentJson<Refusal>(
                client, "reserve", $"{name}/lookup", "unavailable", HttpStatusCode.UnprocessableEntity))).ToArray());
        var identity = providers.Selection(Accounts.Select(name => new RequestProviderOffer(name.ToString(), [])))
            .Choose([], "W").PinForQuotes("key");
        var fallback = new RequestProviderFallback<PartnerIntent, PartnerReceipt, Refusal>(providers,
            (key, no) => no.Key == key && no.Code == "NotAccepted");
        var round = new ProviderQuoteRound<PartnerIntent, PartnerQuote>(TimeSpan.FromSeconds(5),
            (_, offer) => offer.PriceCents, Accounts.Select((name, i) =>
                (providers.Select(name.ToString()), model.Quote.BindSingleAttempt((_, _) =>
                {
                    observations++;
                    return responses[i].Task;
                }))).ToArray());
        return await round.AdvanceAsync(fallback, identity, new("order", "sku", 1), checkpoint,
            win => win.Receipt.Reference, _ => "no", () => "empty", ct);
    }
}

sealed class Ledger(List<char> calls) : HttpMessageHandler
{
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage message, CancellationToken ct)
    {
        if (message.Method != HttpMethod.Get || message.RequestUri?.AbsolutePath.EndsWith("/lookup/key", StringComparison.Ordinal) != true)
            throw new Exception("Unexpected commitment");
        var account = message.RequestUri.AbsolutePath[1];
        calls.Add(account);
        return Task.FromResult(calls.Count < 3
            ? new HttpResponseMessage(HttpStatusCode.UnprocessableEntity) { Content = JsonContent.Create(new Refusal("NotAccepted", "key")) }
            : new HttpResponseMessage(HttpStatusCode.OK) { Content = JsonContent.Create(new PartnerReceipt(account.ToString())) });
    }
}

namespace Fulfillment.Application
{
    internal sealed record PartnerIntent(string OrderId, string Sku, int Quantity);
}
