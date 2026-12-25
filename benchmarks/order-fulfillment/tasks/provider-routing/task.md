# Keep reservations with their original provider

Each warehouse can now choose who holds inventory for its new orders.
Changing that choice must never move an accepted reservation, including
one still waiting for confirmation. A lost reply must not lead to a
second reservation at a different provider.

Keep the [existing public contract](../partner-reservation/task.md) for
admission, status, conflicts, validation, recovery within five seconds,
and local inventory. Each order has one reservation across warehouses.
An identical submission after a routing change still returns an empty
202. A different quantity or SKU still returns 409. Existing completed
and pending reservations belong to North. Honor that choice for every
lookup and submission, even if the current warehouse now prefers South.
Do the same for new reservations across later changes and restarts.

## Host contract

The host supplies the current warehouse through `PartnerSite` (A or B)
and its assigned provider through `PartnerRoutes:A` and `PartnerRoutes:B`
in appsettings.json. A new configuration takes effect at restart.
Both providers speak the original reservation protocol. North listens on
loopback port 8181 and South on 8182. Their keys are independent. Only
the provider that took a request can return its original reference.

The warehouse controls the assignment. Keep the HTTP request and response
bodies unchanged. Preserve previous reviews, local stock and picking pages.
