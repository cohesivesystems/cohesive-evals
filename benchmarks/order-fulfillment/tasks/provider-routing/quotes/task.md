# P5 · Compare offers before committing stock

For orders in the trusted QuoteOrders list get competing prices from every
permitted account able to meet all the requirements. Request prices concurrently
after accepting the intent. Keep orders outside the list and previously
accepted work on their original terms. West joins North and South on port
8183 with the same reservation and release protocol.

POST /quotes is a side-effect-free estimate. Send only the reservation body
(orderId, sku, quantity). Accept only HTTP 200 with the same orderId and
a positive integral priceCents up to 2147483647 for the whole order. Ignore
invalid, unavailable or missing offers. Allow one 650 ms window from starting
the round. Decide when all candidates answer or the deadline expires. Ignore
late replies. Compare by price, then eligible customer preference, then
warehouse order. Do not let clients choose terms. Existing admission and
replay rules still apply. No eligible provider means 409 before admission.
If no valid offer arrives, finish the accepted intent as Declined.

Fix the ordered valid offers before the first reservation lookup. Only the
winner may receive a lookup or submission unless it permanently refuses the
key under P4. In that case proceed to the next ranked valid offer. Never
re-quote a completed selection, including on replay, restart, cancellation or
a change of policy. A crash before choosing can restart the read-only round.
Keep the P4 status, five-second recovery and compensation requirements.

Price selection only. There is no purchase, currency conversion or spending
limit in this step.
