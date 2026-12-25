Implement POST /orders/{id}/extend-pack, a bodyless warehouse command to fill a
packed order to five units. Keep the existing API and inherited data working.

The local demo gateway supplies exactly one X-Warehouse-Role header. Only the
case-sensitive value supervisor is allowed. Missing, repeated or other values
return 403 {"code":"Forbidden"} before revealing whether the order exists.
This is a simulated gateway grant. Keep existing application identity and scope.

An authorized unknown order returns 404. Require a Packed order off shipping
hold with exactly one reservation, whose positive quantity equals the remaining
units (no prior shipment). For zero reservations return 409 {"code":"NoReservation"}.
For multiple return 409 {"code":"AmbiguousReservation"}, even for one SKU.
For an ineligible order or more than five units return 409 {"code":"Ineligible"}.
Check status and hold first, then cardinality, then quantities.

At five units this is a successful replay. Otherwise, require the SKU's
max-per-order limit to allow five and enough available stock for the difference.
Failure of either returns 409 {"code":"StockUnavailable"}. Atomically deduct
only that difference and set both remaining and reservation quantity to five.
Keep the same reservation identity, SKU, order status and hold. All refusals and
replays leave business state unchanged. A storage failure may return 5xx but
must never leave partial writes. Handle concurrent retries and different orders
competing for the same stock, including after restart.

On success or replay return 200 and a fresh post-commit balance, exactly
{"id":"example","sku":"widget","quantity":5,"remaining":5,"availableStock":7}
with the actual identifiers and current availability. Existing shipping,
inventory and details reads must agree. Subsequent shipment must work normally.

Use the starter's architecture and normal persistence path. Add runnable
regression tests under tests for success, replay and refusal. Do not change
dependencies. The provided database already contains Packed order pack-demo
with one two-unit reservation of pack-demo-sku and ten available. You can use
it locally. Evaluation starts from an independent restore with additional rows.
No schema change is needed. Support the offline --migrate entry point even if
it is a no-op. Run the build and tests and describe them in SUBMISSION.md.
