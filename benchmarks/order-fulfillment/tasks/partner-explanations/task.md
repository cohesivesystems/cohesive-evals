# Explain an order's delivery terms

A console operator needs to explain the ship date and delivery note at any
recorded revision of a partner order. Include the winning value and source,
the operator or known source revision, every present lower-priority proposal
in priority order, and the rule and reason. Preserve ties, including a
change of winner that leaves the displayed value unchanged.

GET `/orders/{id}/delivery/explanation` returns the latest committed decision.
Use `?at=0` for the opening at upgrade or creation, or a positive number for
the corresponding later change. Use a separate sequence per order. Advance
once when the committed proposals, field attribution or override identity
change. A retry, rollback or omitted field cannot invent a proposal.
A source that explicitly confirms a value advances its own field revision.

```json
{
  "revision": 0,
  "date": {
    "field": "requestedShipDate", "rule": "date/v1",
    "priority": ["operator","planning","partner"],
    "winner": {"source":"planning","value":"2027-02-20","actor":null,"revision":900},
    "alternatives": [{"source":"partner","value":"2027-02-09","actor":null,"revision":9}],
    "reason": "source-priority"
  },
  "note": {
    "field": "deliveryNote", "rule": "note/v1",
    "priority": ["partner","planning"],
    "winner": {"source":"partner","value":"Side dock","actor":null,"revision":null},
    "alternatives": [{"source":"planning","value":"West gate","actor":null,"revision":900}],
    "reason": "source-priority"
  }
}
```

Use `only-source` for a single candidate and `absent` with a null winner
for none. Source IDs and rule versions are stable across display renames.
Keep a proven field revision, including a field present in the last planning
patch. Leave an unknown revision null. Never backdate an opening or infer
a field revision just from the latest order update.

Return 401 without credentials, 403 to other roles before disclosing existence,
and 404 to operators for missing orders or revisions. Keep private request
data, internal keys, override tokens and credentials out of this response.
Do not change delivery semantics or any earlier guarantees.
