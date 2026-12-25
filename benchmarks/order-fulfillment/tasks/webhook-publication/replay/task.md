# W9 · Bring a new shipment subscriber up to date

When a customer joins, allow an authorized replay of retained shipments after
an agreed shipment ID (exclusive) through enrollment. Continue with live
shipments immediately. Compare opaque IDs for equality. Never infer order
from ID text. Use the sender's shipment history and the original event facts.
Keep the ID across destinations, attempts, payload versions and restart.

Use the existing trusted subscription configuration. A replay subscription
specifies the requested `replayAfter` and the administrator's `historyAfter`.
Both must name the same retained shipment. Reject blank, missing, mismatched
or unknown boundaries, or a replay without a requested and granted shipment
topic, before sending. The shipment replay grant covers no other topics.
Ordinary subscriptions omit both fields and keep W8 behavior. Apply W8
filters to historical and live facts. The sender is stopped for provisioning
after prior customers have settled. The one-host deployment resumes with
the same database. Settings remain fixed after enrollment.

## Independent checks

1. A (v1) receives two one-unit shipments on separate orders, a partial
   shipment on the held order, a draft cancellation and another single
   shipment. Use the second ID as the boundary. Observe the original IDs
   and acknowledgements at A. B has received nothing.
2. Add B (v2) requesting both topics with only a shipment grant. On separate
   restores run all shipments and final shipments only. In the latter run,
   first try an earlier unauthorized boundary, a missing grant and an
   unknown boundary. Require startup refusal and unchanged receiver logs.
3. Withhold B's acknowledgement for the historical partial (all) or the
   historical single (final only). During this hold, finish the held order,
   ship another one-unit order and cancel a new draft. A must receive every
   new event once. B must receive the unrelated live shipment while held.
   B must see no attempt for the successor of its held partial until that
   partial is acknowledged. Verify all other eligible deliveries before
   killing the sender. Require another retry after replacement.
4. Release the hold. Expect exactly the selected facts, original IDs, signed
   payloads, stable retry bytes and one customer effect per pair. Count raw
   attempts, including repeats that the receiver deduplicates. Allow retries
   only for the deliberately stalled pair. Check settled W6 histories,
   absence of excluded history and refusal of excluded manual redelivery.
   Require a quiet restart. Use inherited command and observation deadlines.

This is a bounded retained suffix with a continuous live tail. It excludes
online grant edits, multi-host registration, retention expiry and arbitrary
disjoint ranges. Run W1–W8 with replay settings omitted.
