# Authoritative orders with the entity runtime

[Events SDK](https://github.com/cohesivesystems/cohesive/pull/1154) · [Service SDK](https://github.com/cohesivesystems/cohesive/pull/1160) · [Pinned packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-eb8d653f) · [Derived changes](derived.patch) · [Business events](business.patch)

The application no longer supplies a SQL reducer, an append trigger, a stream reader or repair SQL.
Both replays start at the verified H2 cutover. Each uses the original repository for shipping reads
and the [existing operator](../../sdk/operator.patch) for offline repair. The new HTTP branch maps
an uninterpretable stream to 503.

| Replay | Shipment of one unit | Cancellation of the remaining two | Meets the named quantity event requirement |
|---|---|---|---|
| [Derived](derived-results.json) | Changes to released and remaining | Changes to status, cancelled units, remaining, released and hold | No |
| [Business](business-results.json) | UnitsShipped(1) | RemainderCancelled(2) | Yes |

Both use the same opening and checks. The derived variant is a control for observable equivalence.
Only the business variant satisfies the entire [practice constraint](../practice.md).
The [original references](../README.md) stay available on their original SDKs. This is
a development replay with a newer SDK. No new author sessions or performance comparison.

## What the application declares

```csharp
var changes = domain.OrderTransitions;
var orderRuntime = EntityRuntime.For(domain.Orders).EventSourced()
    .Record(changes.Ship, (_, input) => new OrderQuantity(input.Quantity), changes.UnitsShipped)
    .Record(changes.CancelRemainder, (order, _) => new OrderQuantity(order.Remaining), changes.RemainderCancelled);
```

The derived variant stops at `EventSourced()`. Both keep the existing field visibility and actor
policy. The explicit variant uses two versioned evolution definitions with the same quantity
payload type. The shipment reads its quantity from input. The parameterless cancellation
captures the remaining balance before clearing it. The command and its evolution share
`ShipUnits` or `CancelUnits`, including the machine movement and assignments. Admission checks
remain on the command. Evolution never credits stock.

The PostgreSQL binding checks the projection and expected stream position under lock. Before
commit, the SDK verifies that applying the retained action reconstructs the whole proposed state.
The order, event, public audit and inventory credit share one transaction. The mapped table remains
a synchronous projection for relational queries. This binding uses the native transaction directly.
The separate Marten replacement-history adapter assumes a complete state in its latest entry.

## Atomic cancellation

Both variants use the same [Process](OrderCancellation.cs) and [service binding](atomic.patch).
The original manual transaction is preserved in the [earlier replay](https://github.com/cohesivesystems/cohesive-evals/tree/2e03d1da/benchmarks/order-fulfillment/tasks/order-recovery/events/sdk).

1. `Process.Atomic` reads the order under the stream lock. A partition-scoped query requires
   exactly one reservation. Its quantity bounds the remaining units.
2. A previous cancellation returns `Replay` before either transition runs. For a new cancellation,
   `TryTransition` maps an ineligible order to `Conflict`. A strict inventory transition credits
   the locked order’s remaining quantity. A failed credit rolls back the order and its event.
3. The subject service inherits the `fulfillment.write` grant, local ownership check and
   five-second command timeout. The host requires an authenticated actor with audit attribution.
   The storage binding permits only the declared reservation query. `StateOnly` uses the
   cancelled balance for retries without adding a command receipt table.
4. `MapServices` prepares the group and maps its POST. Both applied and replayed outcomes read
   the same typed balance as the GET after commit. The read can observe later changes. A failed
   response read cannot undo a committed cancellation. Retrying does not credit stock again.

```csharp
var cancellation = new OrderCancellation(domain);
var service = Service.Define(new("fulfillment/cancellation"), new("1"), cancellation.CancelRemainder.Provenance)
    .Subjects<RemainderOutcome>(new("fulfillment.write"), r => r
        .Ok(RemainderOutcome.Applied, RemainderOutcome.Replay)
        .NotFound(RemainderOutcome.Missing)
        .Conflict(RemainderOutcome.Conflict, "OrderRemainderNotCancellable"),
        access: new("demo", new(FulfillmentDomain.PartitionField)))
    .Post("cancel", "/orders/{id}/cancel-remainder", cancellation.CancelRemainder,
        project: (context, id) => ReadBalance(id, context.CancellationToken))
    .Build();
var storage = persistence.ForServices(atomicReceipts: AtomicReceiptPolicy.StateOnly,
    authorizeQuery: (_, _, query, _) => ValueTask.FromResult(query == cancellation.Reservation.Reference));
app.MapServices(service, storage, new("fulfillment", FulfillmentStoragePolicy.LocalPartition));
```

The [prior binding](https://github.com/cohesivesystems/cohesive-evals/blob/ee3219b1/benchmarks/order-fulfillment/tasks/order-recovery/events/sdk/atomic.patch)
used separate `PrepareAtomic` and `MapAtomicPost` calls and an explicit status list.
The Process, event declarations, H2 input and grading assertions are unchanged.

The [cancellation contract](../../../remainder/task.md) specifies 409 for conflicts. This service
returns `{"code":"OrderRemainderNotCancellable"}` where the earlier handler returned an empty 409.
The additional checks use a separate restore. They require 401 without authentication, 404 for a
missing order, and the coded 409 for a fully shipped order or multiple, insufficient or absent
reservations. Each refusal must leave every database row version unchanged.

## Independent observations

[The replay](replay.py) uses the same [HTTP assertions](../../recovery_checks.py) and
[authority probes](../authority_checks.py) as the SQL references. It also checks the physical
action shape. A sibling restore supplies a genuine two-unit shipment. The grader swaps only
stream entries in a disposable database, leaving the cancelled row and audit in place.
One unit produces two remaining and one released. Two units produce one remaining and none
released. A missing interior event yields 503 and blocks the entire repair batch. The broken
controls still challenge a stale reader, an omitted private field and a second stock credit.

Each replay passed six read rounds, four row restorations across two losses, and the
deferred commit failure, retry and gap checks. Both retained all 372 earlier observations
across revisions (35), attribution (12), audit (15) and five cancellation schedules (310).
The original oracle fixes the balances independently of the actions under test.

Enrollment and repair require a maintenance window. Full folds are bounded to
10,000 entries and 16 MiB per order. A lost suffix needs independent evidence. No Cosmos
event binding, upcasting or online repair is exercised here.

During development, SDK 33ae5f50 rejected the parameterless selector at registration.
The replacement pin fixes that contract. An early inspection expected a lowercase JSON
property. The private typed payload uses `Quantity`. The final checks require that exact field.

## Reproduce

Keep the [H2 inputs and environment](../../README.md#reproduce). Use fresh output paths.

```sh
gh release download eval-sdk-eb8d653f --repo cohesivesystems/cohesive --dir "$scratch/event-sdk"
for mode in derived business
do
    python3.11 "$tasks/order-recovery/events/sdk/replay.py" "$mode" "$scratch/postgres" \
        "$scratch/recovery-postgres/checkpoint.dump" "$scratch/event-sdk" "$scratch/event-$mode"
done
```
