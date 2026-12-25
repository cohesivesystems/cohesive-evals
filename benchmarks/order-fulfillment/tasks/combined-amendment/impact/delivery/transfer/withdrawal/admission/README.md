# C7 · A second assignment before stock admission

The [task](task.md), [schedule and oracle](admission_checks.py), provider
gate, [runner](qualify_c7.py) and [negative controls](test_admission.py)
were frozen at `2c71e5ffe` before any application edits. Each arm starts
from its [C6 grade](../results.json) and restores its original C3 revision 9
or 10 database for each scenario. The Cohesive package pin stays at
`0.1.0-eval.693bd2aa`.

**All three final references passed 43 scenarios each.** Each run covers
three admission schedules, five withdrawals, nine stock transfers, 19
previews and seven customer delivery schedules. Across the three new
schedules each application completed seven moves with 14 fresh provider
operations. A denied move added no reservation or customer notification.

The later [SDK replay](exclusive/README.md) removes the application's
Departure entity and assignment Process wrapper. Its results and SDK pin
are separate from the original comparison. The [routed replay](reaction/README.md)
then shares the provider lookup between assignment and activation. It retains
the first withdrawal failure and reruns all 43 scenarios on the corrected SDK.

The [named channel replay](channel/README.md) keeps the assignment as a
transition, makes the PostgreSQL binding explicit and moves provider
selection into one SDK policy. It passed all 43 scenarios and reproduced
the previous replay's delivery identities and provider selections.

## What the barrier proves

An order starts in west. Operator B moves it to east. While stock work
cannot progress, operator A tries central. Repeat the conflict on a fresh
host with a new preferred provider. Let the transfer finish and retry the
same request for central. The assignment must now succeed. A second
schedule first completes west → east, then protects east → central while
the previous successful transfer could still be visible. The final move
back to east uses the new preferred provider. In the third schedule the
challenger starts during the first transaction's deferred commit trigger.

| Check | Conventional C# | Alchemy | Cohesive |
| --- | --- | --- | --- |
| Earliest durable stock intent | Transfer row in the assignment transaction | Transfer state from the Assigned event | Subscription starts a Process after commit |
| Independent pause | Gateway before stock mutation | Gateway before stock mutation | PostgreSQL before the new Process instance insert commits |
| Conflict protection | Lock the order and check the last transfer | Aggregate checks current transfer when deciding Assign | Consume the current reservation once inside the assignment Process |
| C7 application diff | Unchanged | [7 added, 4 removed](alchemy.patch) | [28 added, 11 removed](cohesive.patch) |

The inline applications have no visible gap between assignment and intent.
The [gateway](closed_gateway.py) records deferred attempts and returns 503
before applying them. Cohesive has a real gap. A trigger signals entry via
a sequence that is visible outside the blocked transaction. The grader
checks the committed instance count and requires zero new stock calls.
It repeats the barrier after killing the host. The trigger controls timing
only. The independent HTTP, customer and stock checks decide correctness.

The overlap probe observes the first commit trigger and launches the
challenger before the first response. It exercises one schedule. It does
not establish correctness for every possible interleaving.

## Findings

* **Conventional C#** already holds the row lock while checking and writing
  a transfer. Its source digest is identical to C6.
* **Cohesive** originally returned 204 for both competing requests. Checking
  the monitor before calling the Process missed both the empty interval
  and the interval where an earlier transfer still showed Transferred.
  The original overlap returned 204 twice. A first attempt to add a move
  number to the imported entity changed the ingestion definition and
  failed setup on the inherited checkpoint. No cursor was reset.
* **Alchemy** protected the assignment in C6. After restart it accepted a
  valid later move, delivered its notifications and stayed in Reserving.
  The independent gateway saw no request for that event during the progress
  window. This also happened with a completed prefix. The reference now
  routes each move to its own policy key. An older handler checks the event
  ID before advancing a transfer. The aggregate still owns serialization
  per order. Startup recovery can resume the current pending transfer.

### Cohesive

The monitor supplies the last successful event ID or an initial sentinel.
The order ID scopes that value. The first departure consumes the initial
key. While there is no new Process, a challenger tries to consume the same
key again. Even a stale successful event points to a key already consumed.
Only a new successful transfer creates another opportunity to move.

```csharp
if (found.Entity.Warehouse != edit.Warehouse)
{
    if (!edit.Eligible) return false;
    var taken = await process.PointRead(domain.Departures, edit.DepartureId);
    if (taken.Entity != null) return false;
    await process.Transition(depart, edit.DepartureId, edit);
}
await process.Transition(AssignmentChange.Transition, edit.Id, edit);
```

The marker, assignment and event publication share the existing atomic
transaction. Same-warehouse retries bypass the marker. The stock Process
and its provider protocol are unchanged. This costs one retained departure
per successful change. The test starts before the first transfer. Deploying
onto data with existing transfers would require a migration to account for
prior departures, and safe retention requires an explicit stale-request rule.

### Alchemy

```ts
export class Transfer extends Domain.Policy("Transfer", {
  from: Intake, on: [Assigned], key: Schema.String,
  keyOf: { Assigned: ({ event }) => event.move?.eventId }
}) {}
```

The move ID selects a policy instance. An owner-only event has no move key.
The existing stock gateway, idempotency keys and customer policy stay intact.

Two extra runs isolate those edits on the empty-history schedule only.
[Changing the key alone](controls/key.patch) let the later move finish.
[Guarding the order-keyed handler alone](controls/guard.patch) reproduced
the stall without a stock request for that move. An initial guard-only
probe failed TypeScript compilation because the service binding applied
only to one branch. Parenthesizing the conditional fixed that probe.
These observations identify a useful routing change without establishing
the exact scheduler or lease cause. Pass the corresponding control patch
with `--only empty` to reproduce either probe.

## Reproduction

Use the [C6 procedure](../README.md) to locate the matching qualified
application directories. Each C3 root must have the sealed reference, grade
and both archives. Cohesive uses the C3 publication replay. Use fresh output
directories with the same local Docker images as C6.

```sh
python3.11 qualify_c7.py conventional "$c3_conventional" "$c6_conventional" "$out/conventional"
python3.11 qualify_c7.py alchemy "$c3_alchemy" "$c6_alchemy" "$out/alchemy" --overlay alchemy.patch
python3.11 qualify_c7.py cohesive "$c3_publication" "$c6_cohesive" "$out/cohesive" --overlay cohesive.patch
python3.11 -m unittest test_admission test_admission_evidence
```

Omit the overlay to try the unmodified C6 reference. Use `--only empty`,
`--only previous` or `--only overlap` for an isolated diagnostic. An incomplete
run cannot receive a passing grade. The [evidence](results.json) includes
the independent receiver traces and setup and behavioral failures. Counts
use Git numstat against each C6 parent, including formatting and excluding
the harness. There were no model sessions or author-effort measurements.
