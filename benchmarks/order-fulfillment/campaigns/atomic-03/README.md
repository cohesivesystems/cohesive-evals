# Declarative cancellation on the compact fulfillment host

[Tracking issue](https://github.com/cohesivesystems/cohesive-evals/issues/278) · [SDK PR](https://github.com/cohesivesystems/cohesive/pull/927) · [Before and after](cancellation.patch) · [Replay evidence](results.json)

The comparison starts with [the prepared host](../atomic-02/) and pins the
[28 packages](dependency-manifest.json) from afcaf3c2. Only the cancellation
declaration and route change in the application. Both fixtures, the
reservation query, order and stock transitions, migration and participant
tests stay the same. The reference solution stays outside author inputs.

## Before

The process checked the length of a two-row array and indexed it twice.
The handler constructed a demo identity, ran the process, caught the provider
row-limit exception, checked for a rejected credit and switched on the result.

```csharp
var rows = await process.Query(Rows, id);
if (rows.Length != 1)
    return RemainderOutcome.Conflict;
```

## After

```csharp
internal readonly ProcessQuery<string, CancellationRow> Reservation =
    ProcessQuery.ExactlyOne(queries.CancellationRows, new("1"), maximumBytes: 65536);
```

The process still locks the order before reading its reservation. Revision 2
now consumes a scalar. Missing or multiple matches abort the transaction.
Before, a zero or two-row match returned Conflict before either write.
Both forms yield HTTP 409 in this application. They would differ if the
process wrote state before checking cardinality. The SDK test exercises
that rollback and separately checks byte-budget failure.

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

The existing request middleware supplies the fixed demo identity and caller
cancellation. Admission runs before invocation. Row and projection grants
remain explicit on the prepared command. This isolated SDK pin leaves the
parallel Identity work untouched and does not qualify directory membership
revocation. GetBalance is a separate post-commit read under the demo's
single-warehouse policy. The HTTP callbacks live in ASP.NET outside Process IR.

## Source size

| Nonblank lines including comments | Prepared | Declarative |
|---|---:|---:|
| Process class | 25 | 23 |
| POST handler or mapping | 22 | 9 |
| Cancellation file | 92 | 76 |
| Full production application | 1090 | 1074 |
| Participant tests | 333 | 333 |

No model sessions were launched. These counts exclude SDK implementation
and generated code. They provide no token or latency measurements.

## Replay

Use the private transfer-05 inputs, pinned Docker images and local package
feed containing dependency-manifest.json. Supply a fresh output directory.

```sh
PYTHONPATH="$PWD" python3.13 benchmarks/order-fulfillment/probes/transactional-command/replay.py \
    .benchmark-runs/transfer-05 .benchmark-runs/declarative-replay \
    --atomic-feed .benchmark-runs/atomic-278/afcaf3c2/packages --declarative
```

The driver checks both historical overlays and applies the new delta to a
reference copy. It grades cancellation-first, shipment-first and three races,
runs the submitted tests and forces a stock refusal in a disposable copy.
The final report is written only after balance, stock and shipping state
are verified after restart.
