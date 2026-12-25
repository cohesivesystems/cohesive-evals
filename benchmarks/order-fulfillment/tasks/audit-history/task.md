# Show committed order changes

An operator needs to check the hold allowance and unshipped balance before and after each edit. Keep the existing endpoints and their behavior. Make the upgrade safe to repeat on the existing database.

Add `GET /orders/{id}/history`. Return 404 for a missing order. For an existing order return 200 with this JSON shape, shown after a two-unit release.

```json
{
  "id": "example",
  "opening": {"status":"Packed","held":true,"remaining":3,"released":0,"cancelled":0},
  "changes": [
    {
      "summary": "Released allowance 0 → 2",
      "fields": {"released":{"before":0,"after":2}}
    }
  ]
}
```

- Opening means the state at rollout, or at creation for a later order. Never invent earlier edits. Counts are units. Use the shipping response for status, hold, remaining and released. Cancelled counts units cancelled by cancel-remainder, initially zero.
- Return one change per committed order edit affecting those fields in commit order for that order. Include only changed fields and their actual old and new JSON values. Ignore rejected, unchanged and rolled-back work. Replaying a completed cancellation adds nothing. Successive valid quantity commands remain separate edits.
- Use these labels in this order for the summary. `status` → Status, `held` → Held, `remaining` → Remaining, `released` → Released allowance, `cancelled` → Cancelled units. Write each as `Label old → new`, with lowercase booleans and unquoted status names. Join with ` · ` (one space on each side of the dot).
- Return exactly the specified fields. Keep private notes, internal identifiers, stock details and all other data out of both summaries and structured values. A read returns the complete timeline for this small workload.
- Immediately after a successful response the history must agree with the order. Preserve the same history through restart and repeated upgrade. Supply migration instructions and tests.
