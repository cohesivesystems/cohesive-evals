using System.Net;
using Cohesive.Simulation;
using Cohesive.Simulation.Generation;
using Cohesive.Transitions.Assurance;
using Fulfillment.Application;

var ship = TransitionAssurance.Prepare(new FulfillmentDomain().OrderTransitions.Ship);
bool CheckShip(ShippingExample sample)
{
    var before = new Order("test", "local", OrderStatus.Packed, false, sample.Units);
    var result = ship.Execute(before, new ShipQuantity(sample.Requested), new("ship"));
    var allowed = sample.Requested > 0 && sample.Requested <= sample.Units;
    return result.Decision.IsAccepted == allowed && result.Outcome == allowed &&
        (allowed ? result.State.Remaining == sample.Units - sample.Requested : result.State == before);
}

var examples = Simulation.Define<ShippingExample>(b => b
    .Member(x => x.Units, Gen.Int32(1, 10))
    .Member(x => x.Requested, Gen.Int32(0, 12)));
var check = examples.Compile().CheckProperty(seed: 42, property: CheckShip,
    options: new(requiredPassedCases: 40));
Checks.That(check.Status == PropertyCaseRunStatus.Passed, $"Ship failed: {check.BestCounterexample}");

var connection = Environment.GetEnvironmentVariable("ConnectionStrings__Orders")
    ?? throw new InvalidOperationException("Expected a dedicated PostgreSQL database.");
// Start again after disposal for a cold restart. ApplicationProcess.Migrate invokes --migrate.
await using (var host = await ApplicationProcess.Start(connection))
{
    using var missing = await host.Http.GetAsync("/orders/missing/shipping");
    Checks.That(missing.StatusCode == HttpStatusCode.NotFound, "Expected missing order");
}
Console.WriteLine("Existing shipping checks passed.");

public sealed record ShippingExample(int Units, int Requested);

internal static class Checks
{
    public static void That(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}
