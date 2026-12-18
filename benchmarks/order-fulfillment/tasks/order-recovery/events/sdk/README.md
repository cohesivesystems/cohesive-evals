# Authoritative orders with the entity runtime

[SDK PR](https://github.com/cohesivesystems/cohesive/pull/1154) · [Pinned packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-fd1540b2) · [Derived changes](derived.patch) · [Business events](business.patch)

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
gh release download eval-sdk-fd1540b2 --repo cohesivesystems/cohesive --dir "$scratch/event-sdk"
for mode in derived business
do
    python3.11 "$tasks/order-recovery/events/sdk/replay.py" "$mode" "$scratch/postgres" \
        "$scratch/recovery-postgres/checkpoint.dump" "$scratch/event-sdk" "$scratch/event-$mode"
done
```
