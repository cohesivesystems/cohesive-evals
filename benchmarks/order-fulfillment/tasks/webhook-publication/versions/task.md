# W7 · Upgrade subscribers separately

A customer adopting the new shipment and cancellation format must be able to upgrade independently of another customer receiving the same events. Operators must still be able to resend a historical delivery exactly as the customer originally received it.

## Contract

Continue W6. A subscriber's optional integer `payloadVersion` selects 1 (default) or 2 for both topics. Refuse unsupported versions at startup. Keep the existing subscriptions, event identity, signing protocol, acknowledgements and operator API. Both customers receive the same business event ID in their Idempotency-Key and body. The following examples define the exact JSON shapes. IDs vary and object member order is immaterial on first delivery.

| Topic | v1 | v2 |
| --- | --- | --- |
| Shipment | `{"eventId":"e","orderId":"legacy","quantity":1,"remaining":1}` | `{"eventId":"e","version":2,"type":"shipment","orderId":"legacy","data":{"shippedUnits":1,"outstandingUnits":1}}` |
| Draft cancellation | `{"eventId":"f","orderId":"d","status":"Cancelled"}` | `{"eventId":"f","version":2,"type":"draft-cancelled","orderId":"d","data":{"status":"Cancelled"}}` |

Versions describe the public payload. A change of version never creates another business event. Redelivery uses the exact original bytes for the addressed pair and the current signing key. Only a new attempt is recorded.

## Independent observations

1. Restore the inherited held order. A uses v1, B uses v2, both with grants and preferences for both topics. Release one additional unit. Ship one unit and cancel a new draft. Observe both signed inboxes and the operator histories.
2. Stop the sender after acknowledgement. Swap the payload versions, rotate both keys and restart with the same database and inboxes. Ship the last unit and cancel another draft. Require each new event in the newly selected formats, with no repeats of settled events.
3. Use the W6 operator route to redeliver each original event to each recipient individually. The old shipment must still report one unit remaining after the balance reaches zero. Check the recipient, identity, exact byte digest, new signature, absence of duplicate effects and append-only attempt history. Keep all other histories and inboxes unchanged.
4. Refuse a configuration with B on version 3. Restart with valid configuration, require quiet inboxes, unchanged histories and zero remaining. Preserve W1–W6 on the same final applications with version omitted.

Use W5 observation deadlines and W6 credentials. This is a settled cutover with one sender and fixed grants. Outstanding retries during a version change, concurrent rolling deployments and data retention expiry are outside this stage.
