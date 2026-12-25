# Typed host for atomic cancellation

[Tracking issue](https://github.com/cohesivesystems/cohesive-evals/issues/277) · [SDK PR](https://github.com/cohesivesystems/cohesive/pull/922) · [Exact host diff](host.patch) · [Results](results.json)

Starting from [atomic-01](../atomic-01/), this replay changes the SDK pin
and the host in RemainderCancellation.cs. The Process.Atomic declaration,
transitions, query, database migration, participant tests and evaluators
are unchanged. No model was called.

## Before

The constructor unpacked the generated model and bound the executor.
Each request then constructed its activation and decoded the terminal result.
Excerpts omit the authorization callbacks and HTTP mapping.

```csharp
var binding = persistence.BindAtomic(model.Definition, Scope, model.Dependencies,
    authorizeResource, authorizeQuery: authorizeQuery, receipts: AtomicReceiptPolicy.StateOnly);
executor = EphemeralProcessExecutor.BindAtomic(binding);
```

```csharp
var attempt = Guid.NewGuid().ToString("N");
var result = await executor.ExecuteAtomicAsync(context, new(new(attempt), new("1")),
    PortableValue.Concrete(model.Definition.Definition.Input, ObservationValue.FromString(id)),
    new(Scope, new(attempt), new(InteractionDurabilityDemand.ActivationLocal,
        InteractionVisibilityDemand.ActivationLocal), model.Provenance), TimeSpan.FromSeconds(5));
// After checking the disposition and searching operation evidence for a refusal
var outcome = result.Decision.State.Terminal!.Detail!.Value!.Value!.Value.Deserialize<RemainderOutcome>();
```

## After

```csharp
cancel = persistence.PrepareAtomic(commands.CancelRemainder,
    new("fulfillment", FulfillmentStoragePolicy.LocalPartition),
    (context, _) => ValueTask.FromResult(IsDemo(context)), timeout: TimeSpan.FromSeconds(5),
    authorizeQuery: (context, reference, _) =>
        ValueTask.FromResult(IsDemo(context) && reference == commands.Rows.Reference),
    receipts: AtomicReceiptPolicy.StateOnly);
```

```csharp
var result = await cancel.ExecuteAsync(context, id);
if (result.IsTransitionRejected) return CancelConflict();
return result.RequireResult() switch
{
    RemainderOutcome.Missing => Results.NotFound(),
    RemainderOutcome.Conflict => CancelConflict(),
    RemainderOutcome.Applied or RemainderOutcome.Replay => await GetBalance(id, cancellationToken),
    _ => throw new InvalidOperationException("Unknown cancellation outcome.")
};
```

Both handlers also catch the row-limit exception around execution. This
particular query returns one row per reservation, so overflow proves the
order is ineligible. The host keeps that interpretation local. The demo
uses a fixed caller. A real host must admit the caller and authorize the
full projection and each entity. The executor never retries a failed commit.

## Comparison

| Nonblank lines, including comments | Original | Prepared |
|---|---:|---:|
| Host declaration through constructor and identity helper | 20 | 17 |
| Cancel method, including overflow handling | 32 | 22 |
| RemainderCancellation.cs | 108 | 92 |
| Full application | 1106 | 1090 |
| Participant tests | 333 | 333 |

The replay checks the same two starter fixtures and the same five
cancellation schedules. It runs participant tests separately and forces
credit refusal in a disposable copy to check rollback after restart.
Source size excludes the SDK itself. No token comparison is implied.

## Replay

Use a fresh output directory, the original transfer-05 archive, pinned
Docker images and the [exact 28-package release](dependency-manifest.json)
from SDK 7a85eb0f. Keep dependency-manifest.json alongside the packages.

```sh
PYTHONPATH="$PWD" python3.13 benchmarks/order-fulfillment/probes/transactional-command/replay.py \
  .benchmark-runs/transfer-05 .benchmark-runs/prepared-replay \
  --atomic-feed .benchmark-runs/atomic-277/7a85eb0f/packages --prepared
```

Only the isolated reference workspace receives the two patches.
Omit --prepared and use the original feed to replay atomic-01.
