# C6 · Stop a transfer before releasing the original reservation

An operator needs to stop a warehouse transfer while the replacement
reservation is unresolved. Keep the original unit protected. The approved
warehouse and its customer notifications remain part of the record.
Cancelling a transfer leaves the order open.

Continue each [C5](../task.md) application from its qualified source,
including the [last Cohesive replay](../bindings/README.md). Restore the
same C3 revision 9 and 10 databases. Retain C3 previews, C4 notifications
and all nine C5 timelines. Use the existing gateway, tickets and keys.

## Operator contract

* A console operator sends a bodyless POST to
  `/orders/{id}/warehouse/transfer/{eventId}/cancel`. Check authority
  before lookup (401 anonymous, 403 partner). Return 404 for no transfer,
  409 for a stale move or a release or normal compensation already underway.
* Accept while waiting for reserve with 202. Once acknowledged, the decision
  survives restart, even if the original call committed. Repeat requests
  return 202 while pending and 204 when cancelled. Once release has won,
  return 409 even when its reply is unavailable.
* Expose Cancelling then Cancelled on the existing transfer view with the
  original move fields. Keep tickets private. While a transfer is unsettled
  reject a new move to a different warehouse with 409, leaving history,
  recipients and stock untouched. A retry of the same assignment remains 204.
* Resolve the actual reserve disposition. Undo a confirmed replacement
  exactly once logically with the original ticket. A refusal needs no undo.
  Never release the original on the cancellation path. Keep the original
  provider and move ID across replacement and reconcile a lost undo reply.
  A timeout cannot decide the result.

## Independent timelines

Hold the provider reply after its commit. Exercise reserve success, reserve
refusal, a second interruption after undo, release already committed and
a normal reversal already committed. During each hold challenge the pending
assignment with a competing move to central. On restart switch provider
preference from harbor to delta. Observe the exact stock ledger, operator
view, assignment history and customer trace, including a final quiet restart.
Keep the C5 progress and silence windows. This slice starts with a visible
transfer. A new move after cancellation needs a separate stock repair rule.
