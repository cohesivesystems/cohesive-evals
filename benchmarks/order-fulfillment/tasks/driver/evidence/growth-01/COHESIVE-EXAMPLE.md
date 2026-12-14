# Offline checks with Cohesive

This example exercises the existing inventory limit. It needs no host or database. Add these references inside the existing ItemGroup in `tests/Fulfillment.Tests/Fulfillment.Tests.csproj`. Keep the framework and application references.

```xml
<PackageReference Include="Cohesive.Transitions.Assurance" Version="[0.1.0-eval.138e3588]" />
<PackageReference Include="Cohesive.Simulation" Version="[0.1.0-eval.138e3588]" />
```

Replace the placeholder in that project's Program.cs. Prepare the transition once. Each call takes an explicit starting state and returns the candidate state, typed outcome and execution decision.

```csharp
using Cohesive.Simulation;
using Cohesive.Simulation.Generation;
using Cohesive.Transitions.Assurance;
using Cohesive.Transitions.IR;
using Cohesive.Transitions.Execution;
using Fulfillment.Application;

static bool Matches(OfflineTransitionResult<InventoryItem, bool> result,
    TransitionDecisionKind decision, bool outcome, InventoryItem state) =>
    result.Decision.Kind == decision && result.Outcome == outcome && result.State == state;

var limit = TransitionAssurance.Prepare(new FulfillmentDomain().InventoryTransitions.SetLimit);
var before = new InventoryItem("sample", "local", Available: 10, MaxPerOrder: 3);
var applied = limit.Execute(before, new QuantityLimit(5), new("raise"));
if (!Matches(applied, TransitionDecisionKind.Applied, true, before with { MaxPerOrder = 5 }))
    throw new InvalidOperationException("Expected the new limit.");

// Carry the returned state into the next command.
var denied = limit.Execute(applied.State, new QuantityLimit(0), new("zero"));
if (!Matches(denied, TransitionDecisionKind.AdmissionRejected, false, applied.State))
    throw new InvalidOperationException("A zero limit must leave the item unchanged.");

var inputs = Simulation.Define<QuantityLimit>(row => row
    .Member(x => x.MaxPerOrder, Gen.Int32(1, 20))).Compile();
var run = inputs.CheckProperty(seed: 42, property: input =>
{
    var result = limit.Execute(before, input, new("sample"));
    var expected = input.MaxPerOrder == before.MaxPerOrder
        ? TransitionDecisionKind.NoChange : TransitionDecisionKind.Applied;
    return Matches(result, expected, true,
        before with { MaxPerOrder = input.MaxPerOrder });
}, options: new(requiredPassedCases: 32));
if (run.Status != PropertyCaseRunStatus.Passed)
    throw new InvalidOperationException(run.ToString());
Console.WriteLine("Offline checks passed.");
```

Run `dotnet restore tests/Fulfillment.Tests` once to update the lock after adding references. Then use the locked restore and run commands in `tests/Fulfillment.Tests/README.md`.

An accepted decision can be `Applied` or `NoChange`. A failed Requires guard gives `AdmissionRejected`. An authored rejection path gives `DomainRejected`. Keep conflicts and execution failures distinct. An offline decision alone cannot establish a database commit.
