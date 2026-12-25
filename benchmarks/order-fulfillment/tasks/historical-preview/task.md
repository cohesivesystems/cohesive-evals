# Preview a release and shipment at a past order revision

A warehouse operator investigating a missed shipment wants to try a different sequence
of partial releases and shipments without committing any of them.

`POST /orders/{id}/revisions/{revision}/preview` takes a JSON array of one to eight steps.

```json
[{"operation":"release-quantity","quantity":1},{"operation":"ship","quantity":1}]
```

- Use the same console access as historical reads. Return 401 without credentials,
  403 for the integration identity (even for missing orders), and 404 for an unknown
  order or revision. Revision zero is the opening.
- Only the two operations shown above are supported. Reject the entire plan with 400
  for invalid length, malformed steps or nonpositive quantities.
- Return 200 with an ordered array of `{accepted,state}`. Each state is the shipping
  view (`id,status,held,remaining,released`) immediately after that step. A business
  conflict returns `accepted:false`, keeps the previous state and continues.
- Start from the requested revision, even if the real order has since closed. Start each
  preview independently. Follow the same rules as the live commands.
- Never write to the live system, append activity or events, publish work, or call
  downstream services. Preserve prior history, hold reasons, recovery and reports.
