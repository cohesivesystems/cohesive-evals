# W4 · Independent customer recovery

Continue W3 with two subscribers authorized for both topics. When one customer stops replying, fulfillment and the other customer's notifications must continue. Keep retrying the unavailable customer independently, including after sender replacement. Retain each recipient's acknowledged progress. Recover all missing deliveries when service returns. Preserve W1–W3 contracts.

## Fixed checks

Run twice on fresh restores, reversing the unavailable recipient. Both customers authenticate each request and commit once per event ID. The healthy customer replies 204 immediately. The other commits but withholds every reply until released.

1. Release another unit and ship one from the existing held order. Observe both inboxes, allow one second for the healthy acknowledgement to settle, then kill only the sender.
2. Restart with the same database and keys, still withholding replies. Witness another attempt at the outstanding event. Ship the last unit of the same order. Create and cancel six drafts. Read the final balance. Each order request retains its five-second fixture limit.
3. Require the healthy customer's complete set of eight events within ten seconds of the last command. No attempt at its first acknowledged shipment may recur after restart. Give the new acknowledgements one second to settle, then require silence at that customer through a further 2.5 seconds of outage and the other customer's recovery.
4. Release stalled replies. The receiver drops held connections and acknowledges new attempts. Require all eight acknowledged at each customer within ten seconds, with stable authenticated bytes per recipient, common event identities, exactly eight customer commits each and a quiet third start.

The two deadlines are local liveness checks. No ranking by speed, retry count, delivery order or implementation technique. A transport duplicate during unsettled acknowledgement remains admissible. W5 covers ordering separately.
