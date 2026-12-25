using Cohesive.Execution;
using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Transitions.Execution;
using Fulfillment.Application;

// Exercise the registered receipt transitions with both possible winning accounts.
foreach (var provider in new[] { "North", "South" })
{
    var builder = WebApplication.CreateBuilder(args);
    builder.Configuration["PartnerSite"] = "A";
    builder.Configuration["PartnerRoutes:A"] = provider == "South" ? "North" : "South";
    builder.Configuration["PartnerAlternates:A:0"] = provider;
    PartnerReservations.Register(builder);
    await using var app = builder.Build();
    var reserve = app.Services.GetRequiredService<
        EntityDecisionEffect<PartnerReservation, PartnerIntent, PartnerReceipt, Settlement, bool>>();
    var release = app.Services.GetRequiredService<
        EntityRequestEffect<PartnerReservation, ReleaseIntent, PartnerReceipt, bool>>();
    var choices = app.Services.GetRequiredService<ReservationChoices>();
    var accounts = app.Services.GetRequiredService<RequestProviders<ReleaseIntent, PartnerReceipt>>();
    var plan = choices.Pin("order");
    var initial = new PartnerReservation("order", "local", "6162", 2, plan, "", false, "", "", false);
    var settle = OfflineTransition.Prepare(reserve.Record);
    var record = OfflineTransition.Prepare(release.Record);
    var refused = new Settlement("", "", true);
    var wireKey = plan.Split(':', 3)[2];
    var winner = accounts.Select(provider).Pin(wireKey);
    var confirmed = new Settlement("hold", winner, false);
    foreach (var cancelling in new[] { false, true })
    {
        var before = initial with { ReleaseRequested = cancelling };
        Require(reserve.IsPending(ObservationValue.FromObject(before)), "pending");
        foreach (var result in new[] { refused, confirmed })
        {
            var execution = settle.Execute(before, result, new("decision"));
            var after = execution.State;
            Require(execution.IsAccepted && reserve.Retains(after, plan, result), "retained decision");
            Require(!reserve.Retains(after, plan, result with { ReturnKey = "wrong" }), "wrong winner");
            Require(!reserve.IsPending(ObservationValue.FromObject(after)), "terminal");
            Require(!settle.CanApply(after, confirmed) && !settle.CanApply(after, refused), "immutable");
            var shouldRelease = cancelling && result == confirmed;
            Require(record.CanApply(after, new("returned")) == shouldRelease, "release admission");
            if (!shouldRelease) continue;
            var (identity, request) = release.Prepare(ObservationValue.FromObject(after));
            Require(identity == winner && request == new ReleaseIntent("order", "hold"), "return account");
            var closed = record.Execute(after, new("returned"), new("release"));
            Require(closed.IsAccepted && release.Retains(closed.State, winner, "returned"), "release receipt");
        }
    }
    Console.WriteLine($"{provider} passed");
}

static void Require(bool condition, string operation)
{
    if (!condition) throw new InvalidOperationException(operation);
}
