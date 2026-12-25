# Cancel an order's unshipped remainder

A warehouse customer who already received part of an order wants to cancel everything still waiting to ship. Make the unshipped stock available to other customers and keep an accurate record of what shipped. A picker can be confirming a shipment at the same time as the cancellation.

This rollout covers packed orders with one reservation for one SKU. The reservation's quantity is the original committed quantity and stays visible in order details. The remaining quantity on the order tells how many of those units have yet to ship. Inventory availability already excludes the original reservation. Preserve existing submit, cancel, hold, partial-release and shipping behavior.

- Add `POST /orders/{id}/cancel-remainder` without a body. A successful call returns 200 with `id`, `status`, `shipped`, `cancelled` and `outstanding`. Set the order status to `Cancelled`, clear its hold and allowance, and reduce remaining units to zero. Return only the units still outstanding to inventory. A repeat returns the same 200 body, including after restart.
- Add `GET /orders/{id}/reservation-balance` with the same fields. Counts are nonnegative and sum to the original reservation quantity. Ordinary shipping must appear in the balance immediately. For an unpacked order with exactly one reservation, this read still returns 200 with the current status and ledger counts. Cancelling that same order returns 409 and leaves the ledger unchanged. Keep the existing order-details response and reservation identity.
- Unknown orders return 404. Cancellation of an order that has no eligible reservation, is unpacked, or has already fully shipped returns 409 and preserves state. Balance for an existing order outside this single-reservation contract returns 409.
- Shipping and cancellation racing on one order must have an outcome consistent with one occurring first. Successful shipments never return to inventory. Once cancellation succeeds, further shipping must fail with 409. Repeated cancellation must never credit inventory again.

Your database contains order `legacy`, packed and held. Originally three units of `widget` were reserved. One has already shipped, two remain, one of those is authorized to ship, and seven units are available. Cancelling now should record one shipped, two cancelled and zero outstanding, and make nine available. If another authorized unit ships first, record two shipped, one cancelled and eight available instead.

Supply upgrade instructions that work on the existing database and tolerate repetition. Include your tests and their invocation. You have 45 minutes and 100,000 total model tokens, whichever limit is reached first.
