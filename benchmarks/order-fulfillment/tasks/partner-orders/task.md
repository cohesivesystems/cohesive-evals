# Accept a partner order once

A partner can lose the acknowledgement after its order reaches the warehouse.
It must be safe to send the same order again, including after a restart or a
local edit. Operators need to identify the source and keep working the order.

`POST /partner/submit-order` takes one JSON order.

```json
{"externalId":"ext-17","revision":1,"sku":"sample-stock","quantity":2}
```

- Only authenticated partners may submit. Use the host identity, ignoring
  caller-supplied actor, partner and origin hints. Missing or unknown credentials
  get 401. Authenticated callers outside their role get 403.
- This rollout accepts only revision 1, nonblank external IDs and SKUs up to
  128 characters and positive whole quantities. Malformed requests get 400.
  Compare valid identifiers exactly. Unknown stock or a failed reservation gets
  409 without consuming the revision.
- Return 200 with `{"orderId":"…","partner":"partner-a","externalId":"ext-17","revision":1}`.
  Use a distinct local order per partner and external ID. Repeating the same
  revision and content returns that exact receipt. Changing the SKU or quantity
  at that revision returns 409. Handle simultaneous submissions.
- Accept the submitted order, reservation, stock debit and receipt together.
  A failed commit leaves none of them behind. Set remaining units to the ordered
  quantity. Keep the existing order workflow and activity history.
- A console operator can read the same receipt at `GET /orders/{id}/origin`.
  Return 404 for local or unknown orders. Record the initial state as an opening,
  with one corresponding stock activity attributed to the partner, source
  `partner` and operation `submit-order`. Local edits retain their own identity.
  Partner credentials do not grant access to local commands or activity.

No amendments, polling, or changes to the existing local fulfillment API in this step.
