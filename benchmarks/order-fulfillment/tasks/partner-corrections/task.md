# Keep receiving orders when a carton count is wrong

The [carton partner](../partner-formats/task.md) sometimes supplies an
invalid pack. Keep receiving the rest of the page and subsequent pages.
A pack is invalid if either factor is nonpositive or their product exceeds
2,147,483,647 units. The factors are signed 32-bit integers. Other fields
are well formed and valid changes have enough stock.

Keep a durable issue per partner, external number and revision. An invalid
record must leave orders, reservations, origin, history and stock untouched.
Advance past it only once the issue is durable. An entire page can be invalid.
Continue to use the configured identity even if the payload claims a different one.

The partner sends a correction under the **same revision**. Apply it through
normal intake, then mark that issue resolved. A repeat, restart or late copy
of the bad record must neither apply the correction twice nor reopen the issue.
Preserve the old order ID, push receipt and previously saved cursor.

Console operators can look up a single issue with
`GET /partners/{partner}/issues/{externalId}/{revision}`. Return 404 when
there was no issue, 401 without credentials and 403 for non-console callers.
Return 200 with exactly these fields for an issue.

```json
{"partner":"partner-b","externalId":"ext-17","revision":3,"reason":"InvalidPack","resolved":false}
```

Only this pack error is recoverable. Do not skip publication conflicts,
unreadable responses or storage failures. Keep all previous behavior.
