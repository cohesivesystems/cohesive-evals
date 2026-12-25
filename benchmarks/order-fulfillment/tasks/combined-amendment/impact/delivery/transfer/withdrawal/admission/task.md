# C7 · Keep one warehouse transfer outstanding from assignment commit

Once an operator moves an order, another operator must not redirect it
until replacement stock is confirmed and the original reservation is
released. This includes the interval before a transfer worker has admitted
the move. A customer may already have seen the new warehouse.

Continue the three [C6 applications](../README.md) on the same revision 9
and 10 restores. Keep their API, authorization, history and delivery rules.

* The first eligible assignment returns 204. A conflicting eligible
  destination returns 409 without changing the owner, publishing an event
  or scheduling another reservation. A repeat of the committed assignment
  returns 204. A partner cannot assign (403).
* Preserve that decision after abrupt replacement with different routing
  preferences. The outstanding move retains its event identity, provider,
  original warehouse, quantity and recipients. Complete it exactly once
  logically. A previous successful move cannot authorize skipping a new one.
* After successful transfer, retry the previously conflicting destination.
  It must now succeed with a fresh identity, the then-current policy and
  the actual previous reservation as its starting point. Check customer and
  stock histories again after a quiet restart. Retain the C6 rule for a
  cancelled or otherwise unresolved transfer.

## Independent schedule

Restore revision 9 separately for each schedule. Operator B commits the
protected move. Operator A challenges it. Use the existing base policy,
switch to preferred on the first restart and restore base for the last.

| Schedule | Completed prefix | Protected move | Challenger |
| --- | --- | --- | --- |
| empty | none | west → east | central |
| previous | west → east | east → central | east |
| overlap | none | west → east | central, submitted while the winner is committing |

For overlap, observe entry to a deferred commit trigger before launching the
challenger. Check the same conflict again after the assignment commits.
In each case keep the next stock decision unavailable across replacement.
Challenge the assignment on both hosts, then open the gate. Verify the
complete ordered chain of provider keys, tickets and actual stock, and the
exact audience per event. Holders may issue retries with identical inputs.

Use physical gates appropriate to the existing persistence boundary. For
an asynchronous Process, stop its first durable insert before it commits.
Prove that there is no new checkpoint and no provider call. For an inline
intent, assignment and admission are indivisible. Witness the intent and
deny the first external reservation before it can mutate stock. Do not
claim a separate pre-admission interval on those applications. A missing
gate witness invalidates the run. Never infer the race from a short sleep.

Require all five C6 withdrawals, nine C5 transfers, 19 C3 forecasts and seven
C4 delivery schedules on independent restores. These are reference checks.
There is no latency, model effort or arbitrary concurrency claim.
