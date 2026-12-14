# Recovering outstanding refunds

The [application change](recovery.patch) upgrades the [portable worker](EFFECTS.md) to [SDK ea80ba49](https://github.com/cohesivesystems/cohesive/releases/tag/eval-delivery-recovery-ea80ba49). It adds two scheduling columns. During migration, the predecessor is stopped and the original capture or refund key is copied into `delivery_key` for unresolved work. New work pins its key on first claim. A receipt and the release of its pin commit together.

## What happened on replacement?

[Eight independent restores](recovery.json) crossed four predecessors with two lost replies. Each run killed the host three times and sent 20 concurrent customer POSTs in five groups. All eight recovered the original receipts, with one capture POST and one refund POST observed at the processor.

| Worker before upgrade | Lost capture reply | Lost refund reply |
| --- | --- | --- |
| Atomic admission and original store | Recovered | Recovered |
| SQL dispatch | Recovered | Recovered |
| Entity delivery | Recovered | Recovered |
| Portable effects | Recovered | Recovered |

The private processor counts incoming GETs and POSTs separately from committed movements. In a lost-reply run, a lookup can recover a committed receipt. A duplicate POST would increment the request count even if the provider deduplicated it. These runs do not establish exactly-once transport.

## Changing the refund key

Both controls start with the portable worker and lose the refund reply. The [same planted edit](wrong-key.patch) makes the replacement select the capture key for refunds.

| Replacement | Refund POSTs after upgrade | Committed refunds overall | Independent observation |
| --- | ---: | ---: | --- |
| Previous SDK | 1 | 2 | `recovered-retry-ledger` detected a duplicate |
| Updated SDK and migration | 0 | 1 | `refund-restored` expired with `RefundPending` |

The updated control made **zero provider calls** after replacement. It deliberately fails the recovery deadline. The SDK parks a key mismatch for operator reconciliation. The application reports pending until the original key is restored and the row is made due. The [SDK tests](https://github.com/cohesivesystems/cohesive/blob/ea80ba49ddeb90946358d1ff55804ceda728075f/src/Cohesive.Tests/Postgres/PostgresEntityDeliveryTests.cs) verify parking and repair directly. The ledger check alone cannot distinguish parking from an idle worker.

## Other checks

- Three fresh restores per SDK alternated the previous and updated applications. Both passed the submitted offline and integration checks and retained payment recovery on every restore. The [earlier five-second miss](EFFECTS.md) remains unexplained. No deadline changed.
- The two-crash and pending-retry scenarios, 64 seeded HTTP replays and 3,452 lifecycle observations matched. So did five authorization cases and the bounded simulation.
- A separate [inspection project](Effects.cs) uses public processor declarations and the original locked test dependencies. Ten eligibility checks and 20 receipt transitions passed. [Removing the capture guard](missing-prerequisite.patch) failed the independent eligibility table.

[Reproduce the matrix and controls](README.md#reproduce). These are maintainer runs. Original author submissions and grades remain frozen.
