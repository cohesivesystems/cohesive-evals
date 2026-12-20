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
