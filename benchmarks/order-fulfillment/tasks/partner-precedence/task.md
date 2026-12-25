# Reconcile warehouse planning with partner requests

Warehouse planning can propose a ship date and a delivery note for an existing
partner order. Different sources have authority over different fields.

* Honor a manual ship date first, then planning's date, then the partner's.
* Prefer the partner's note, otherwise show planning's note.
* Keep accepting updates from a source while another wins. Releasing an
  override or withdrawing a proposal reveals the next eligible value immediately,
  even when the sources are offline. Return an empty string for no value.
* Retain the I7.1 console, retry and inventory guarantees. Release can proceed
  with a known planning date even when the partner date is unknown. Without
  either date, keep the override and return PartnerDateUnknown.

## Planning contract

POST `/orders/{id}/planning` with the planning credential. Link every proposal
by local order ID and its existing partner and external ID together. The
credential supplies the source. Ignore identity hints in headers and JSON.

```json
{"partner":"partner-b","externalId":"ext-17","revision":800,
 "requestedShipDate":"2027-02-20","deliveryNote":"West gate"}
```

A positive integer revision orders planning updates for that order alone.
Supply either field or both. Omission retains the previous contribution.
Use `withdrawDate: true` or `withdrawNote: true` to remove a planning field.
The fixtures use valid ISO dates and nonempty notes, without explicit nulls.

Return 204 for success, an exact retry or a stale revision. Reject conflicting
content at the current planning revision with 409. Missing credentials return
401 and other callers 403. Return 400 for incomplete links, nonpositive
revisions, no edits or setting and withdrawing the same field. Unknown order
returns 404 and a mismatched link 409. Refusals and retries cannot change state.

Planning must leave partner progress, origin revision, inventory, earlier
explanations and operator ownership intact. Keep late and repeated partner
amendments harmless. Preserve existing orders and outstanding work on upgrade.
