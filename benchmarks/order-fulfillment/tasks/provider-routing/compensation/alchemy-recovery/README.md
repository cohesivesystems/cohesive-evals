# Recover an accepted cancellation while the policy is waiting

The [recorded miss](../subjects/rechecks.json) was a five-second wait for the
first release attempt. The application had already returned 202, blocked
submission and exposed Releasing. North saw neither a lookup nor a POST.
The same frozen application passed on another restore and again in review.
The saved lease had already expired before that miss. We have no queue trace
from that run, so its precise cause remains unknown.

## Reproduction

The original handoff includes the legacy reservation's policy inbox and a
60-second lease left by the killed worker. The startup sweep reads the
aggregate and can finish the reservation even while that lease is held.
A later cancellation, however, depends on a new delivery after the sweep.

The [diagnostic](qualify_recovery.py) restores the original database twice.
In each disposable copy it moves the start and end of that one inbox lease
to simulate a recent worker loss, retaining its original duration. No other
row or provider clock is changed by the diagnostic. HTTP and account ledger
assertions still come from the [common grader](../verify_compensation.py).
A missing lease or one that expires during the run invalidates this probe.
It is specific to this frozen Alchemy host and archive.

| Application | Handoff | Result |
|---|---|---|
| Frozen | Recent worker loss | Same five-second timeout. ReleaseRequested remained in the inbox with 34.5 seconds left on the lease. |
| Repaired | Recent worker loss | Passed while ReleaseRequested was still queued with 28.3 seconds left. |
| Repaired | Unmodified | Passed the same checks on an ordinary cold restore. |

## Change

The [repair](wakeup.patch) keeps the native decision, policy and external
system. After a committed cancellation returns a pending decision, the host
schedules a second check after 500 ms. Concurrent cancellation retries share
one pending check per order on this single runner. The check runs the startup
reconciliation logic, reads the current aggregate, confirms any ambiguous
reservation first and releases only when a receipt is still missing. Only
the startup sweep removes a marker and only at the observed revision.
If the host dies before the check, the durable marker survives.

A provider request may overlap normal policy delivery. Both use the same
original account and key. The provider must deduplicate requests, and the
aggregate accepts a repeated matching receipt. This check covers one active
host and does not establish a bound on duplicate HTTP calls.

## Run

Use the [Alchemy compensation output](../README.md) and the original
handoff named by the frozen manifest. See [results](results.json) for both
application digests, lease observations and independent grades.

```sh
p=benchmarks/order-fulfillment/tasks/provider-routing
PYTHONPATH=. python3.11 "$p/compensation/alchemy-recovery/qualify_recovery.py" \
  "$scratch/return-alchemy/work" "$temp/run/routing" "$scratch/return-alchemy-recovery"
PYTHONPATH=. python3.11 -m unittest discover -s "$p"
```
