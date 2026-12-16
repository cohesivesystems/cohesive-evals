# Cohesive SDK

Use `cohesive capabilities` for the offline index, `cohesive find "goal"` to search,
`cohesive learn TOPIC` for guidance and `cohesive examples` for runnable examples.
Check exact signatures against the application with
`cohesive lookup SYMBOL --lockfile src/Fulfillment.Application/packages.lock.json --manifest /opt/cohesive/dependency-manifest.json`.
An optional package needs a reference and restore.

## SDK capabilities

- assurance (Cohesive.Transitions.Assurance) — Test transitions offline and generate cases with TransitionAssurance.
- entity-delivery (Cohesive.Adapters.Postgres.Integrations) — Deliver durable HTTP requests from persisted entity state with RequestEffect and DeliverFrom.
- external-postgres (Cohesive.Adapters.Postgres) — Query external PostgreSQL tables with ReadTable, composite keys, LeftJoin, GroupBy, Sum and All.
- http-api (Cohesive.Adapters.AspNet) — Bind an HTTP endpoint to an entity transition with FromBody.
- machine-replay (Cohesive.Transitions) — Handle repeated actions in a state machine using NoChange.
- materialization (Cohesive.Adapters.Postgres) — Maintain a persisted view asynchronously with MaterializeAsyncRows.
- postgres-transactions (Cohesive.Adapters.Postgres) — Apply transitions atomically with InTransactionAsync and PrepareTransition.
- processes (Cohesive.Processes) — Coordinate workflow effects and compensation with process.Scope.
- provider-requests (Cohesive.Integrations) — Call an external HTTP provider with typed rejection and keyed recovery using BindIdempotentJson.
- query-export (Cohesive.Relations) — Export registered relations with QueryModel.Definition.
- validation (Cohesive) — Validate typed inputs with InputValidator.

# Offline checks with Cohesive

This example exercises the existing inventory limit. It needs no host or database. Ensure these references appear once inside the existing ItemGroup in `tests/Fulfillment.Tests/Fulfillment.Tests.csproj`. Keep the framework and application references.

```xml
<PackageReference Include="Cohesive.Transitions.Assurance" Version="[0.1.0-eval.6d792c0b]" />
<PackageReference Include="Cohesive.Simulation" Version="[0.1.0-eval.6d792c0b]" />
```

Try this in a disposable copy of the test project. Prepare the transition once. Each call takes an explicit starting state and returns the candidate state, typed outcome and execution decision.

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
