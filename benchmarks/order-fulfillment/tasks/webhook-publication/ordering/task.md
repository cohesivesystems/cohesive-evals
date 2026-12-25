# W5 · Shipment delivery order

Continue W4. For each subscriber and order, a customer must receive shipments in business commit order. Wait for the previous shipment's HTTP 204 before attempting the next one for that pair, including across sender replacement. An inbox commit without a reply is still outstanding. Keep fulfillment, other orders for that subscriber and other subscribers for the same order moving.

## Frozen observations

Run on two clean restores with the same W4 application configuration and signed inboxes. Reverse the delayed customer on the second restore. Both subscribers are authorized for both topics. All observations in this stage use shipments, including those proving independent progress.

1. Grant another unit on the carried held order. Ship one unit, leaving one. Wait for both inboxes to commit that shipment. One customer acknowledges immediately. The other withholds replies only for this first shipment, including its retries. It would acknowledge the second shipment if attempted.
2. Ship the final unit. Create, submit, pack and ship a one-unit unrelated order through the public API. Require both customers to acknowledge that unrelated order, the healthy customer to acknowledge both original shipments and the delayed customer to retry its first shipment. The latter must have no attempt at the second shipment.
3. Allow a second for acknowledged progress to settle, then kill only the application. Keep the database, keys and receiver histories. Require a further retry of the first shipment with its acknowledgement still withheld. Ship another unrelated order and observe both customers acknowledge it. No settled delivery may be repeated after replacement.
4. Release the withheld replies. Held connections close without acknowledging. On retry the receiver returns 204. Require the first successful acknowledgements on the carried order to be for remaining quantities 1 then 0 at each customer. Detect an early second attempt even if it was later retried in order. Require four distinct signed deliveries per customer with stable identities and bytes across retries, no duplicate customer effects and a quiet third start.

Use the inherited five-second per-command limit and ten-second observation deadlines. Grade the per-customer ledger in append order without comparing clocks or sorting by producer metadata. Do not impose a total order across orders or subscribers. This stage covers successive shipments to a fixed audience. Preserve W1–W4 separately.
