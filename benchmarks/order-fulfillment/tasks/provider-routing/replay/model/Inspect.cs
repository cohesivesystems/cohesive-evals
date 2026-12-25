using System.Text;
using Cohesive.Execution;
using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Prelude;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Compilation;
using Cohesive.Transitions.Execution;
using Cohesive.Transitions.IR;
using Fulfillment.Application;

// Use the application's exact service registration. Never start the host or resolve a store.
foreach (var provider in new[] { "North", "South" })
{
    var builder = WebApplication.CreateBuilder(args);
    builder.Configuration["PartnerSite"] = "A";
    builder.Configuration["PartnerRoutes:A"] = provider;
    PartnerReservations.Register(builder);
    await using var app = builder.Build();
    var effect = app.Services.GetRequiredService<EntityRequestEffect<PartnerReservation, PartnerIntent, PartnerReceipt, bool>>();
    var destination = app.Services.GetRequiredService<RequestDestination>();
    var key = destination.Pin("fixed:wire-key");
    Require(destination.Provider == provider, "warehouse assignment");
    var plan = effect.Record.Compile().Plan ?? throw new InvalidOperationException("Invalid confirmation");
    var sku = Encoding.UTF8.GetBytes("part\0é");
    var before = new PartnerReservation("order", "local", sku, 2, key, "");
    var pending = ObservationValue.FromObject(before);
    Require(effect.Definition.Inspect(pending) == EntityRequestStatus.Ready, "pending eligibility");
    var (retained, input) = effect.Prepare(pending);
    Require(retained == key && input.OrderId == "order" && input.Quantity == 2 && input.Sku.SequenceEqual(sku),
        "durable request projection");

    // The v1 SKU is binary. Request explicit byte encoding for the typed projection.
    var receipt = new PartnerReceipt("receipt");
    var decision = TransitionReferenceInterpreter.DecideFullState(plan, new("confirmation"),
        PortableValue.Concrete(plan.Definition.Input, ObservationValue.FromObject(receipt)),
        PortableValue.Concrete(plan.Definition.Observation, pending));
    Require(decision.IsAccepted, "pending confirmation");
    var recorded = TransitionStateProjector.Apply(pending, decision);
    var after = recorded.Deserialize<PartnerReservation>(bytesEncoding: ObservationBytesJsonEncoding.Base64String)!;
    Require(after.Reference == "receipt" && after.Sku.SequenceEqual(sku) &&
        after with { Sku = sku, Reference = "" } == before, "only the reference changes");
    Require(effect.Reference(receipt) == "receipt" && effect.Retains(after, key, "receipt"), "receipt retention");
    Require(!effect.Retains(after, key + "x", "receipt") && !effect.Retains(after, key, "other"), "stale evidence");
    Require(effect.Definition.Inspect(recorded) == EntityRequestStatus.Recorded, "stop delivery");
    Require(!OfflineTransition.Prepare(effect.Record).CanApply(after, new("other")), "reject overwrite");
    Console.WriteLine($"{provider} passed");
}

static void Require(bool condition, string check)
{
    if (!condition) throw new InvalidOperationException(check);
}
