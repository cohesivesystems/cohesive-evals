# W3 · Authenticate customer notifications

Continue W2. A customer must be able to verify exactly what they received, including a delivery retried after the operator changes their credential. Keep order behavior, payloads, routing, identities and acknowledgement semantics unchanged.

At startup, WEBHOOK_SIGNING_FILE points to a JSON object keyed by subscriber ID. Each entry contains keyId (a short ASCII token) and secret (32 random bytes in standard base64). IDs are local to a subscriber. A configured file requires a usable credential for every subscriber. Fail closed on incomplete configuration. Without this setting the preceding W1 and W2 deployments still work.

Send exactly one X-Webhook-Key-Id and one X-Webhook-Signature. The latter is v1= followed by lowercase hexadecimal HMAC-SHA256 of the exact HTTP body bytes with that subscriber's decoded key. The body includes the stable eventId. The customer checks that it matches Idempotency-Key and deduplicates by that identity. Keep keys out of event records, receipts, output and logs.

On a drained restart the operator may replace one subscriber's credential. Sign pending deliveries with the current credential. Preserve original bytes and event identity. Other customers keep their own credentials. This stage does not require hot reload, overlapping keys, clocks or a replay window.

## Independent observations

Both customers initially use the same key label with different secrets. Submit one shipment to both and one draft cancellation to A. Withhold acknowledgements, kill only the sender, rotate only A and recover against the same two inboxes. Check every attempt before parsing JSON, including retries. Require three customer commits across both phases and a quiet final restart. Reject altered bytes, mismatched customer keys, stale keys and missing or duplicated headers. Run inherited checks separately.
