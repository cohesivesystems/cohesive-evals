# C5 · Transfer a reservation after a warehouse move

Start with the three [qualified C4 applications](../policy/README.md) at
84065990a and their original revision 9 and 10 database restores. Keep the
assignment, audit, preview, authorization and webhook contracts. A console
assignment still returns 204 when committed. Provider I/O is asynchronous.
A rejected or rolled-back move, preview or owner-only edit must make no
reservation call. Notifications are independent of reservation success.

The provider holds the original unit at the order's initial warehouse.
For a committed move, reserve one replacement with the provider from the
trusted assignment decision, even if there are no notification recipients.
Only after confirmation release the source, identifying it by order and
warehouse and supplying the replacement receipt. If reserve refuses, keep
the original. If release explicitly refuses, undo the replacement and
retain the original. Never infer refusal from an outage or missing reply.
The warehouse decision remains committed in both cases. An operator can
inspect the transfer and see when the original remains protected.

## Wire and recovery obligations

* TRANSFER_URL identifies the trusted provider gateway for these deployments.
  POST JSON to reserve, release or undo with exactly orderId, from, to,
  provider, quantity and reference (empty for reserve, otherwise the opaque
  reserve receipt). Idempotency-Key is the shared C4 move event ID plus
  a hyphen and the action. Separate moves have separate keys. GET
  receipts/{key} returns 404 if absent. A 200 response contains a single
  reference string. Reserve returns a ticket or Refused, release returns
  Released or Refused and undo returns Undone. Repeated requests must agree.
  A held reply means the effect committed, but the caller saw no response.
* GET /orders/{id}/warehouse/transfer is console-only (401/403 before lookup).
  Return 404 before admission. Otherwise return exactly eventId, from, to,
  provider, quantity and status. Status is Reserving, Releasing, Compensating,
  Transferred, Declined or Compensated. Do not disclose provider receipts.
* Keep the original provider, move ID and receipt across restarts, even with
  new preferences. Deduplicate by logical operation. Repeating the assignment
  and restarting again must leave settled transfers quiet. The receiver can
  see more than one attempt. A client hint cannot authorize an operation.

## Independent schedule

Run the inherited C3 forecasts and seven C4 timelines. Separately use fresh
restores and a private provider ledger. At revision 9 move west → east.
Hold a reserve reply, then kill and prefer delta instead of harbor. Repeat
with a held release and with a refused release plus held undo. Exercise
reserve refusal, the preferred and quiet audiences, no capable provider,
a deferred commit failure, and revision 10 ownership change without movement.
Inspect both holds during ambiguity and after recovery. Allow 18 seconds for
progress and at least 600 ms of observation after terminal state.

This slice covers one unsettled move per order. Concurrent supersession
and cancellation are C6. The simulator owns the original reservation.
No external calls leave the disposable fixture network.
