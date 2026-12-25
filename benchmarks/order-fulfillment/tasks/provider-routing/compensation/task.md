# Return partner stock when a shopper abandons a draft

A new partner capability lets shoppers cancel draft orders even after external
stock was requested. This supersedes the earlier refusal after admission.
Use the same cancel endpoint. Keep missing orders, invalid requests, conflicting
intents and cancellation outside the draft lifecycle unchanged.

* Cancel first, including a simultaneous admission that loses. Keep the ordinary
  200 Cancelled response. Never contact a provider for that order.
* Admission first. Durably cancel the draft and accept responsibility for returning
  its stock together. Block submission immediately. Return empty 202 while the
  partner outcome is outstanding, including on repeated cancellations. Once the
  receipt is retained, return the original 200 Cancelled response on retry.
* Finish reconciling any outstanding reservation before releasing it. Keep its
  original account and identity even across restarts and warehouse reassignment.
  Identical reservation replays remain empty 202 and conflicting ones 409.
  Neither may reopen a closed reservation.
* Keep the reservation status document. During release report Releasing with
  reference null and revision 0 until confirmation, then the original reservation
  reference and revision 1. Report Released with that reference, revision 2 and
  one additional field, releaseReference, containing the partner's actual receipt.
  Outages must never look like success.

The provider supports POST /releases with JSON orderId and reservationReference.
Use the original Idempotency-Key in this separate operation namespace. Read
GET /releases/by-key/{key} to reconcile. As with reserve, 404 means absent, 201
means created, 200 returns an existing receipt, and a mismatched identity gets
409. A commit can lose its reply. Recover within the inherited five-second
observation window once service resumes, without another user command.

Preserve P1 routing, historical receipts, unrelated orders, warehouse pages,
reviews and local inventory. This is ordinary draft cancellation on a single
active application host. It excludes packed-order remainder changes, permanent
partner refusal and mixed-version writers.
