# W1 · Customer shipment notifications

Continue the repaired remainder application and its live database. A customer needs to learn about every shipment committed after the upgrade, including separate shipments of the same size on one order. Existing shipments, releases, cancelled quantities, rejected commands and aborted transactions produce no notification. Preserve all existing HTTP behavior.

POST JSON to the configured customer URL in SHIPMENT_WEBHOOK. Include exactly eventId (a nonempty opaque string), orderId, quantity shipped and remaining quantity after this shipment. Use eventId as the Idempotency-Key header. Retain the original identity and payload for every retry. A customer records the first delivery per identity and returns HTTP 204 to acknowledge it, including duplicates.

A stalled customer must not block the shipment response. Retry unacknowledged deliveries through process replacement. On the small local fixture, deliver within ten seconds after recovery. Stop retrying acknowledged work. Transport can duplicate attempts.

## Qualification

Restore the parent's three-unit held order with one prior shipment and one unit released. Inject a deferred failure at the authoritative shipment write on an isolated restore. Require a nontransactional witness, unchanged committed quantity and silence. On another restore reject over-shipping, grant another unit, withhold acknowledgements during two successful one-unit shipments and kill the app. Keep the customer ledger alive. Require a retry of the first observed identity, both exact payloads, no duplicate customer effect and a quiet second restart. Run all five inherited remainder schedules on fresh restores. No ordering, authentication, multi-worker or historical delivery claim.
