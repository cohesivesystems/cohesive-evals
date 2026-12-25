# Inspectable atomic cancellation

[Tracking issue](https://github.com/cohesivesystems/cohesive-evals/issues/279) · [SDK change](https://github.com/cohesivesystems/cohesive/pull/932) · [Application diff](service.patch) · [Results](results.json)

The [Service document](service.json) connects POST /orders/{id}/cancel-remainder
to the exact [Process document](process.json) for fulfillment/cancel-remainder
revision 2. The service has its own revision and fingerprint. The process,
query, transaction boundary, identity middleware and tests stay unchanged.

## Before

The [previous host](../atomic-03/) passed a delegate and supplied a conflict
factory for three different causes.

```csharp
app.MapAtomicPost("/orders/{id}/cancel-remainder", cancel.ExecuteAsync,
    admit: (context, _) => ValueTask.FromResult(IsDemo(context)),
    respond: r => r
        .NotFound(RemainderOutcome.Missing)
        .On(RemainderOutcome.Conflict, CancelConflict)
        .OnCardinalityMismatch(CancelConflict)
        .OnTransitionRejected(CancelConflict)
        .OnSuccess(GetBalance, RemainderOutcome.Applied, RemainderOutcome.Replay));
```

## After

```csharp
app.MapAtomicPost("/orders/{id}/cancel-remainder", cancel,
    operation: "fulfillment/cancellation", revision: "1", policy: "fulfillment.demo",
    admit: (context, _) => ValueTask.FromResult(IsDemo(context)),
    missing: RemainderOutcome.Missing, conflict: RemainderOutcome.Conflict,
    conflictCode: "OrderRemainderNotCancellable",
    projection: "reservation-balance", read: GetBalance, statuses: [200, 404, 409],
    projected: [RemainderOutcome.Applied, RemainderOutcome.Replay]);
```

| Condition | HTTP response | Transaction |
|---|---|---|
| No identity, invalid subject, denied admission | 401, 400, 403 respectively | Never invoked |
| Missing | 404 | Completed decision |
| Conflict | 409 with OrderRemainderNotCancellable | Completed decision |
| Singleton mismatch or rejected transition | Same 409 | Rolled back |
| Applied or Replay | Balance read returns 200, 404 or 409 | Already committed |

A 409 alone cannot establish rollback. A balance read can fail after a successful
commit. The projection binding and allowed statuses are visible, while the
read implementation, JSON schema and fixed demo identity policy remain host
code. This replay does not exercise directory revocation or automatic MCP publication.

## Application size

| Nonblank lines including comments | Callback | Service |
|---|---:|---:|
| Process class | 23 | 23 |
| POST mapping including method signature | 9 | 8 |
| Cancellation file | 76 | 74 |
| Production | 1074 | 1072 |
| Participant tests | 333 | 333 |

Counts exclude SDK, generated code and the temporary inspector. No model
sessions ran, so these results do not measure token savings or discovery rates.

## Replay

Use private transfer-05 inputs, pinned Docker images and a local feed
containing the [manifest](dependency-manifest.json) and its 28 packages.
Choose a fresh output path.

```sh
PYTHONPATH="$PWD" python3.13 benchmarks/order-fulfillment/probes/transactional-command/replay.py \
    .benchmark-runs/transfer-05 .benchmark-runs/service-replay \
    --atomic-feed .benchmark-runs/atomic-279/689adb2b/packages --service
```

The driver qualifies both clean starters and applies four overlays to the
reference copy. In a disposable copy the [inspection probe](inspect.cs.txt)
replaces the final RunAsync call. It validates the endpoint metadata with
the SDK, checks the exact process reference and response contract, and saves
both documents before opening a port. The uninstrumented application runs
cancel-first, ship-first, three races and the participant tests. A separate
copy forces inventory refusal and checks balance, stock and shipping after restart.
