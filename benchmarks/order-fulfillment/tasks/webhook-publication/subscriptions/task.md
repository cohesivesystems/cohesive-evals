# W2 · Customer event subscriptions

Continue W1. Two customers want different notifications. Deliver only the event types each customer requested and is allowed to receive. A customer's request cannot grant access. No delivery may go to an unauthorized subscriber, even on retry. No changes to order HTTP behavior.

The host supplies WEBHOOK_SUBSCRIPTIONS, a JSON list of unique customers. Each has a stable id, a trusted url, a granted list and a requested list. The two lists contain event types "shipment" and "draft-cancelled". Treat them as sets. The list is fixed throughout each run, including restarts. Without it, retain the W1 shipment-only contract at SHIPMENT_WEBHOOK. An explicit empty list means no subscriptions.

Preserve W1 shipment payloads. On the first successful cancellation of a draft via POST /orders/{id}/cancel send exactly eventId, orderId and status "Cancelled". A repeated cancellation still succeeds without another notification. A refusal, missing order, cancellation of a reservation remainder and release of held units produce neither event. Follow W1's HTTP 204 acknowledgement and Idempotency-Key rules. The same business event has one identity for every recipient and retry. Different business events have different identities.

## Independent checks

Start each schedule from the same carried order and pre-publication archive as W1. Use two separate receiver ledgers. Mix a shipment with a new draft cancellation, rejected commands and repeat cancellation. Withhold both acknowledgements, kill the host, retain the customer and database state and enable acknowledgements. Require the exact recipient sets and stable public facts within ten seconds, then a quiet restart. Vary the customer preferences independently of grants. Requalify W1 with its original configuration, including rollback and all five inherited schedules.

This stage tests trusted provisioning and fixed choices. Credential rotation, changing an active subscription, replaying older event history and isolating a slow destination are separate exercises.
