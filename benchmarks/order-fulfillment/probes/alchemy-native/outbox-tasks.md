# Shipment delivery changes

These are proposed incremental requests for the [shipment probe](README.md). Show one request at a time to an author. Preserve the database and application after each change. The qualification fixture combines some requests into one deployment and is kept outside the author's workspace.

## 1. Connect the carrier

Send every accepted shipment, including shipments from before this release, to the carrier by HTTP POST. The JSON body has exactly the order ID `id`, order-scoped shipment `key` and positive integer `quantity`. Only a successful HTTP response acknowledges delivery. A rejected shipment creates no delivery. Retrying a shipment must preserve its identity.

## 2. Recover interrupted deliveries

Shipping must remain available during carrier outages. A carrier may return 503 or record a shipment and lose the response. Resume pending deliveries after an abrupt application restart without asking the user to resubmit shipments. The carrier applies a shipment once per (id, key) and acknowledges identical retries. Never reuse an identity for a different payload.

## 3. Dispatch concurrently

A stalled shipment must not block deliveries for another order. Within an order, wait for acknowledgement before delivering the next shipment, in commit order. Preserve these rules while processing multiple outstanding deliveries.

## 4. Add billing

Billing needs the same history and future shipments as the carrier, delivered to its own HTTP endpoint. Each recipient acknowledges independently. A blocked carrier must not hold up billing for the same order. Retain previously acknowledged carrier progress.

## 5. Onboard analytics

Send all historical and future shipments to analytics, with the same ordering, identity and retry guarantees. Existing recipients should continue where they left off.

## 6. Record units

New shipments record the unit of measure `each`. Analytics needs an additional `unit` field, null for historical shipments that lack this information. Preserve the original carrier and billing formats, including pending deliveries. Replaying an old accepted shipment must retain its original meaning.
