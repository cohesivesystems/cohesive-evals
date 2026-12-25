Implement POST /orders/{id}/substitute, a bodyless warehouse command to switch
a packed reservation to the designated replacement SKU pack-demo-sku. Preserve
the existing API and inherited data.

The local demo gateway supplies exactly one X-Warehouse-Role header. Only the
case-sensitive value supervisor is allowed. Missing, repeated or other values
return 403 {"code":"Forbidden"} before revealing whether the order exists.
This is a simulated gateway grant. Keep existing application identity and scope.

An authorized unknown order returns 404. Require a Packed order off shipping
hold with exactly one reservation, whose positive quantity equals the remaining
units (no prior shipment). For zero reservations return 409 {"code":"NoReservation"}.
For multiple return 409 {"code":"AmbiguousReservation"}, even for one SKU.
For an ineligible order return 409 {"code":"Ineligible"}. Check status and hold
first, then cardinality, then quantities.

If already on the replacement SKU, succeed without changing anything, even if
current availability is low. Otherwise require enough available replacement
stock and respect its maxPerOrder or return 409 {"code":"StockUnavailable"}.
In one transaction credit the original SKU, debit the replacement SKU by the
same quantity and switch the reservation SKU. Preserve reservation identity,
quantity and order state. Denials and replays must leave business state unchanged.
A storage failure may return 5xx but must never leave partial writes. Handle
concurrent retries and orders competing for replacement stock across restarts.

On success or replay return 200 and a fresh post-commit balance, exactly
{"id":"example","sku":"pack-demo-sku","quantity":2,"availableStock":8}
with actual order ID, quantity and replacement availability. Inventory, order
details and shipping must agree. Subsequent shipment must work normally.

Add runnable regression tests under tests for success, replay and refusal.
Do not change dependencies. The provided database contains Packed order
pack-demo with one two-unit reservation of pack-demo-sku and ten available.
Evaluation starts from an independent restore with additional rows. No schema
change is needed. Support the offline --migrate entry point even if it is a
no-op. Run the build and tests and describe them in SUBMISSION.md.
