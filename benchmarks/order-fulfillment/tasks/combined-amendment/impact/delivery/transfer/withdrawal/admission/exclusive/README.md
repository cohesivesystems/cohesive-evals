# C7 · Exclusive admission on the publisher

This development replay changes only the Cohesive reference and its local
SDK feed. The [original C7 results](../results.json), controls, runner and
all three reference patches are unchanged. The [application patch](cohesive.patch)
is relative to the sealed C6 application, so it never installs a Departure
table. It uses SDK `d7c33ebde6e5edb493de6d8b030637f604046cce`.

## Observations

[All 43 checks passed](result.json) on fresh restores. The original
Cohesive, conventional C# and Alchemy references each passed the same
checks. Only the SDK replay ran again.

| Scenarios | Result |
| --- | --- |
| 3 overlapping or pending assignments | Both pre-insert barriers witnessed in every schedule. Competing requests returned 409, repeats 204 and partner requests 403. The overlap returned 204 then 409. |
| 5 withdrawals | Three cancellations including interrupted undo. The two late withdrawals returned 409 and finished as Transferred and Compensated respectively. |
| 9 transfers | Provider receipts, compensation, ownership-only edits, unroutable moves and rollback passed. |
| 19 previews | Ten on revision 9 and nine on revision 10, without provider calls. |
| 7 customer deliveries | Actual recipients matched the policy and restart checks. |

The admission schedules produced seven moves, 14 fresh stock operations
and 19 customer deliveries. Lookup attempts are separate from fresh mutations.
This is a controlled set of interleavings, without an exhaustive concurrency claim.

Compared to the original C7 Cohesive implementation, Git counts 26 C# lines
added and 55 removed across six files, excluding package and lock changes.
Relative to C6 the replay adds 25 and removes 37. The SDK commit separately
adds 211 and removes 13 production lines, plus 145 lines of tests and 43 of
documentation. These are reference implementations with no author token data.

## What changed

The transfer still reserves at the destination before releasing the origin,
using the same cancellation and compensation scopes. Its subscription now
declares `.RequireExclusiveAdmission(releaseOn: "Transferred")`. The app
supplies this same subscription to both the publisher and the reader.

```csharp
storage.PublishChanges(domain.Intake, Intake.AssignmentChange,
    FulfillmentStoragePolicy.LocalPartition, required: transfer,
    eligible: move => planner.Choose(move.Partner, move.To).Destination is not null,
    initialization: PostgresSchemaInitialization.CreateIfMissing);
```

The app supplies a pure routing check against a fact derived under the
subject lock. The endpoint no longer reads a potentially stale transfer
head or constructs an eligibility flag. The SDK derives an atomic Process
from the existing transition and subject selector.

```csharp
var set = persistence.PrepareAtomic(AssignmentChange.Transition, edit => edit.Id,
    new("fulfillment", Partition),
    (context, row) => ValueTask.FromResult(row.PartitionKey == Partition
        && context.GetAuditAttribution()?.Source == "console"), TimeSpan.FromSeconds(5));
```

A matching event reserves the order under its subscription authority in
the source transaction. Denial rolls back the write and event. Same-warehouse
edits do not emit a change. The event remains the durable transfer intent.
A worker can start later, load the quantity and execute provider requests.
A matching success releases that emission's claim before cursor advancement.
An earlier completion cannot clear another event's claim. Failed, cancelled
or compensated moves require explicit intervention.

This tests a new subscription from before the first move. Migration from an
existing subscription with pending work requires reconciliation. The
eligibility callback is application code. The test keeps quantity fixed
during admission and does not establish event-time quantity capture.

## Reproduction

Use the [C6 setup](../../README.md) and the complete original C3 publication
restore. Build the SDK feed using the [C3 packaging procedure](../../../../../replay/README.md)
with the revision above and version `0.1.0-eval.d7c33ebd`. The
[manifest](dependency-manifest.json) and package bytes must match the pin.
From the admission directory run

```sh
python3.11 replay_exclusive.py "$c3_publication" "$c6_cohesive" "$feed" "$out"
python3.11 -m unittest test_admission test_admission_evidence test_exclusive
```

The replay creates a disposable binary diff for SDK packages, lock and
source. The frozen runner verifies the C6 ancestor and original databases.
The recorded overlay digest covers that temporary diff. The application
patch digest covers only the C# changes. Reproduction verifies the graded
tree against the independently staged source.
