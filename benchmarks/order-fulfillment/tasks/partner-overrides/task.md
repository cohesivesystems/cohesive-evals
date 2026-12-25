# Keep the operator's ship date when a partner updates an order

A warehouse operator reschedules a partner order. The partner later sends
a different requested ship date and an updated delivery note in the same
amendment. Keep the date promised by the operator, apply the note and let
the operator see why the date was skipped.

Use the same rules for existing and new orders. A date set by an operator
stays protected even if the operator happened to enter the partner's current
date. A date the operator never set follows the partner. An amendment that
only conflicts with a protected date is still accounted for. An omitted
field keeps its current value. A partner cannot declare an operator override.

Only console operators can reschedule an order or read the explanation.
An operator must be able to look up the decision for a previous partner
revision, including after a later edit, restart or change of display wording.
Show the field, the date requested, the date kept and who protected it.

Resume both saved feeds and preserve their outstanding issues, receipts
and prior activity. Keep the [correction rules](../partner-corrections/task.md).
A retry or late amendment must never repeat a decision or change the order.

## Wire contract

On either feed, optional `requestedShipDate` (ISO calendar date) and
`deliveryNote` (nonempty text) extend the existing valid records. Missing
values initially read as empty strings. These exercises use valid dates
and notes, without explicit clears. The push endpoint retains its original
revision-one retry contract.

* Console POST `/orders/{id}/delivery` with `{"requestedShipDate":"2027-02-02"}`
  returns 204. Derive the operator from the credential.
* Console GET on the same route returns `requestedShipDate`, `deliveryNote`
  and `protectedBy` (empty until protected).
* Console GET `/orders/{id}/decisions/{revision}` returns `field`
  (`requestedShipDate`), `label`, `reason` (`ManualOverride`), `requested`,
  `retained` and `protectedBy`. Display label defaults to "Ship date" and
  can change to "Dispatch date". No decision for an unchanged date.
* Missing credential 401, other sources 403, missing record 404.

The grader waits up to 15 seconds for the continuation after a gated page.
It interrupts transactions at the business write and progress commit
boundaries. Missing a barrier is a setup failure.
