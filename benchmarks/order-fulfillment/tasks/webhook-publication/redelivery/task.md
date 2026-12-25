# W6 · Inspect and redeliver a webhook

Continue W5. An operator investigating a missing notification can inspect delivery attempts for one customer and event, then send the exact original notification again to that customer. Each explicit request makes one attempt. Preserve business event identity, subscriber authorization, signature verification and normal automatic delivery progress.

## Fixture contract

- Use the inherited signed shipment and cancellation subscriptions. A receives both. B requests both and is granted only shipments. The operator uses the host's opaque `WEBHOOK_OPERATOR` bearer credential. Missing or incorrect credentials return 401 before lookup. Only the configured destination can receive a redelivery.
- `GET /operations/webhooks/{customer}?eventId=...` returns 200 and an array in attempt order. Each item has just `id` (unique, stable nonempty string), `kind` (`automatic` or `manual`) and `outcome` (`acknowledged`, `failed` or `unknown` for an unsettled attempt). No payloads, credentials or URLs. Unknown customers, events and unaddressed pairs return 404.
- Bodyless `POST /operations/webhooks/{customer}/redeliver?eventId=...` targets a previously acknowledged pair. Return 204 after a 204, 502 for an undelivered attempt, 404 for an absent pair. Failures are visible and do not queue automatic attempts. Never rewind an automatic cursor. Each deliberate POST is a new operation. This stage tests settled pairs and one sender, with fixed destinations and rotating credentials.

## Independent checks

1. Ship one unit on the carried order and cancel a draft. Withhold B's acknowledgement through a retry, then allow normal recovery. Compare every automatic attempt with the signed customer ledgers. Derive event IDs from those ledgers.
2. Replace the sender and rotate B's credential. Verify history survives and unauthorized, unknown and unaddressed requests have no effect. Withhold B's reply to one explicit shipment redelivery, restore it and retry manually. Recheck all histories and both inboxes after each operation.
3. Redeliver only A's cancellation. Require unchanged event IDs and exact bytes, current signatures, one new attempt per request, stable previous entries, one customer effect per original delivery and no other traffic. Check order balance and a quiet third startup with durable history. Use W5 command and observation deadlines. Requalify W1–W5 separately.
