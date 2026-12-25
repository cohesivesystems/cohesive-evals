# W8 · Filter shipment notifications by the committed balance

A customer can opt into shipment progress or just completion. Keep this setting per subscription in `WEBHOOK_SUBSCRIPTIONS`. The optional `shipmentFilter` is `all` by default, `partial` for positive outstanding units immediately after this shipment or `final` for zero. Reject unknown settings at startup. This choice can only narrow an authorized shipment subscription. It never changes draft cancellation routing.

Decide from the shipment as committed even when the order changes before delivery. Preserve W7 formats, IDs, signatures, W6 history, targeted redelivery and W5 ordering. A rejected fact must have no delivery attempts or operator history for that customer. The setting stays fixed through each run.

## Independent checks

On two fresh restores, A uses v1 and B uses v2. Both request both topics. A is granted both and B only shipments. The table names all expected deliveries explicitly.

| Run | A setting | B setting | A receives | B receives |
| --- | --- | --- | --- | --- |
| Progress | partial | all | first, cancellation | first, last, single |
| Completion | all | final | first, last, single, cancellation | last, single |

1. With neither receiver listening, grant another unit on the carried held order. Ship one unit twice. Verify balances of one and zero through the command API. Replace the sender with the same database. Only now start signed receivers and resume. Both shipment facts must be delivered to the witness in order. For the other subscriber require only the matching shipment, including the original one-unit balance for progress.
2. Ship a fresh one-unit order to distinguish final shipments from second shipments. Cancel a separate draft. Use the same identity per fact across all recipients. Compare exact schemas against known inputs and verify every attempted delivery, including duplicates.
3. Use IDs observed at the witness to inspect every pair. Require durable acknowledgement on each selected pair. Excluded pairs return 404 on history and redelivery. Redeliver the qualifying legacy shipment once to the filtered customer. Only its attempt history and inbox may grow. Check the original bytes, one effect per authorized pair and a quiet restart.
4. Probe startup refusal of an unknown filter between valid runs. Run W1–W7 separately with this option omitted. Use the inherited five-second command and ten-second observation deadlines. The test permits failed or interrupted sends while the receivers are offline. It makes no claim about changing filters on existing cursors.
