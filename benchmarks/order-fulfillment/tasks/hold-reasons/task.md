# Explain an order's hold at a past revision

Warehouse staff must record why an order is being held. A console user investigating
a late shipment needs the reason in force at a particular order revision.

- Send `{"reason":"Quality"}` or `{"reason":"Address"}` to the existing hold command.
  A missing, blank, unrecognized or reserved reason is invalid (400 for JSON).
  Preserve the existing shipping response and packed-order rule.
- `GET /orders/{id}/revisions/{revision}/hold` returns `{"held":true,"reason":"Quality"}`
  while that hold is in effect. Use `"Unknown"` for pre-upgrade holds, including an
  opening balance on hold. When unheld, return `{"held":false,"reason":null}`.
  Keep the revision endpoint's console access and missing-revision behavior.
- An episode begins on the change from unheld to held. Partial allowances, shipments
  and reassertions of an existing hold do not replace its reason. Full release ends
  the episode. A later hold has its own reason.
- Never invent or rewrite old reasons. Invalid and aborted changes leave no revision.
  Keep the existing revision, activity, reservation, shipping and daily report contracts.
  Preserve answers through restart, repeated upgrade, order recovery and report rebuild.
