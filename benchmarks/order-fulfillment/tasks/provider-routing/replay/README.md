# P1 replay with retained provider connections

[SDK #1240](https://github.com/cohesivesystems/cohesive/pull/1240) · [Application](PartnerReservations.cs) · [Migration](routing.sql) · [Results](results.json)

The [original comparison](../README.md) stays on its historical packages.
This is a separate implementation on the same Cohesive v1 pending order,
database, search snapshot, reviews and North ledger. The independent grader
and both original grades are unchanged.

## What moves into the SDK

| Responsibility | Original Cohesive P1 | Replay on `62d776db` |
|---|---|---|
| Admission | SQL insert stores provider and key, then a separate query compares duplicates. | `destination.Pin(key)` creates one durable identity. The generic repository creates the entity if absent. The endpoint compares SKU and quantity on conflict. |
| Recovery | A background service scans pending rows, selects a client and reconciles the key. | `DeliverFrom` derives eligibility from the confirmation guard, claims work and resolves the retained account. The original wire key goes to lookup and submission. |
| Recording | A guarded SQL update stores the first receipt. | A typed transition sets the reference. The SDK checks the claim, row version and retained key and reference in the receipt transaction. |
| Status | A store query builds the view. | A typed repository read supplies the same public response. |

The app chooses the trusted warehouse default, assigns stable connection
names, declares the entity, mapping, receipt guard and HTTP responses, and
converts the legacy binary SKU to JSON text. It must keep old connections
bound to the original accounts. Changing a warehouse default is supported.
Repointing an account name or revoking a credential is outside this case.
The order existence check and reservation creation are separate operations,
as in the original application. No order deletion runs concurrently.

## Upgrade and checks

Quiesce v1 before migrating. All legacy reservations belong to North.
The SQL uses the SDK's versioned local key format once per legacy row.
The migration runs twice per restore. A fixed local partition preserves
the one-reservation-per-order rule across warehouses. The app patch also
removes a redundant `Unreachable` branch rejected by the newer generator.
The existing non-reserved branch still handles every non-reserved result.

The first release (`19d0fbaa`) parked the inherited SKU before any HTTP
attempt. A standalone reproduction traced this to binary field conversion.
The corrected release tests binary creation, HTTP delivery and completion.
During development an overlapping order-only primary key produced a 23505
under concurrent admission. With providers offline, 20 new orders receiving
eight simultaneous identical requests each reproduced one HTTP 500 in 160
requests. Aligning the primary key with the repository conflict target
yielded 160 HTTP 202 responses in the repeat. This is a
separate diagnostic, outside the P1 score. A SQL block delimiter typo
during iteration failed setup and received no behavioral credit.

## Reproduction

Download the packages and dependency manifest from the
[verified evaluation release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-62d776db)
into a fresh feed. Use the original Cohesive parent described in
[the P1 instructions](../README.md#reproduce).

```sh
export PYTHONPATH="$PWD"
task=benchmarks/order-fulfillment/tasks/provider-routing
python3.11 "$task/replay/qualify.py" "$parents/cohesive" "$feed" "$scratch/replay"
python3.11 -m unittest discover -s "$task"
```

By default the runner generates a fresh pending order on v1. To reproduce
the exact archived inputs, append `--handoff "$scratch/p1-cohesive"` when
that directory contains the original matching handoff. A newly generated
checkpoint has different IDs and hashes. The replay verifies the source
tree, package hashes and the supplied handoff before running the original
grader. It changes only the migration destination for the first control
and the new admission default for the second. Build and setup failures
cannot count as detections.
