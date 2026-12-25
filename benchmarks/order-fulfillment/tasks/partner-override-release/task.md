# Return a ship date to partner control

An operator can release the manual ship date on an order. Show the latest
date its partner explicitly requested as soon as the release succeeds.
Future date changes from that partner apply normally.

A partner can confirm the operator's date by sending that same date.
An amendment without a date leaves the partner's last request in effect.
Ignore stale revisions and retries. Preserve every prior explanation.

Keep existing orders, including protected dates. If the partner's last date
is unknown, keep the promise and tell the operator why. A fresh explicit
date makes release possible. It does not itself release the promise.

## Console contract

Keep the existing delivery endpoints and response bodies. On a protected
GET `/orders/{id}/delivery`, include an opaque `Override-Id` response header.
It identifies the current manual promise. It survives restart and partner
updates. Each successful manual edit replaces it, even for the same date
and operator. Omit the header when there is no override.

POST `/orders/{id}/delivery/release` with the observed `Override-Id` header
and no body. Use the existing console access rules.

| Situation | Response |
|---|---|
| Missing credential, other source, unknown order | 401, 403, 404 respectively |
| Missing or empty identifier | 400 |
| Current override with a known partner date, or already unprotected | 204 |
| Different override now in effect | 409 with `{"code":"OverrideChanged"}` |
| Current override with no reliable partner date | 409 with `{"code":"PartnerDateUnknown"}` |

A retry after a lost response cannot remove a newer promise. A concurrent
partner amendment and a successful release must leave the newest accepted
partner date in effect. A failed write must leave the prior state intact.
Release never changes the delivery note, inventory, origin revision or
source progress. It must work while the partner is offline.
