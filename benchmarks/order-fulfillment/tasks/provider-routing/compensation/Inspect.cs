using Cohesive.Execution;
using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Transitions.Execution;
using Fulfillment.Application;

// Inspect both application declarations without starting PostgreSQL or a provider.
foreach (var provider in new[] { "North", "South" })
{
    var builder = WebApplication.CreateBuilder(args);
    builder.Configuration["PartnerSite"] = "A";
    builder.Configuration["PartnerRoutes:A"] = provider;
    PartnerReservations.Register(builder);
    await using var app = builder.Build();
    var reserve = app.Services.GetRequiredService<EntityRequestEffect<PartnerReservation, PartnerIntent, PartnerReceipt, bool>>();
    var release = app.Services.GetRequiredService<EntityRequestEffect<PartnerReservation, ReleaseIntent, PartnerReceipt, bool>>();
    var key = app.Services.GetRequiredService<RequestDestination>().Pin("original");
    var initial = new PartnerReservation("order", "local", "6162", 2, key, "", false, "");
    var confirmed = initial with { Reference = "hold" };
    var cancelling = initial with { ReleaseRequested = true };
    var returning = confirmed with { ReleaseRequested = true };
    var closed = returning with { ReleaseReference = "returned" };
    var confirm = OfflineTransition.Prepare(reserve.Record);
    var record = OfflineTransition.Prepare(release.Record);

    // Independent eligibility table. Neither transition may overwrite a recorded receipt.
    foreach (var (row, canConfirm, canRelease) in new[] {
        (initial, true, false), (confirmed, false, false), (cancelling, true, false),
        (returning, false, true), (closed, false, false)
    })
    {
        var value = ObservationValue.FromObject(row);
        Require((reserve.Definition.Inspect(value) == EntityRequestStatus.Ready) == canConfirm, "reserve");
        Require((release.Definition.Inspect(value) == EntityRequestStatus.Ready) == canRelease, "release");
        Require(confirm.CanApply(row, new("second")) == canConfirm, "confirm admission");
        Require(record.CanApply(row, new("second")) == canRelease, "release admission");
    }

    var held = confirm.Execute(cancelling, new("hold"), new("late-confirmation"));
    Require(held.IsAccepted && held.State == returning, "late receipt preserves cancellation");
    var (destination, request) = release.Prepare(ObservationValue.FromObject(held.State));
    Require(destination == key && request == new ReleaseIntent("order", "hold"), "release identity");
    var done = record.Execute(held.State, new("returned"), new("release"));
    Require(done.IsAccepted && done.State == closed, "only release receipt changes");
    Require(release.Retains(done.State, key, "returned") && !release.Retains(done.State, key, "other")
        && !release.Retains(done.State, key + "x", "returned"), "stale receipt");
    Console.WriteLine($"{provider} passed");
}

static void Require(bool condition, string check)
{
    if (!condition) throw new InvalidOperationException(check);
}
