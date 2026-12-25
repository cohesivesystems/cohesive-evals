# W10 · Rebuild an internal shipment register silently

An operator needs an internal snapshot of every retained shipment, including
ones that no customer subscribed to. Refresh it on demand without notifying
anyone or changing delivery progress. An explicit W9 enrollment can still
send eligible history after a refresh.

Continue W9 with the same operator credential. Bodyless
`POST /operations/shipments/rebuild` replaces the snapshot and returns 204.
`GET /operations/shipments` returns 404 before the first build, then 200
and the last completed array. Both require the W6 bearer token and return
401 for missing or invalid credentials when configured. With no operator
configured leave these routes unavailable. Each item has precisely
`eventId`, `orderId`, `quantity` and `remaining`, using original identities
and balances immediately after shipment. Order within the array is immaterial.
Exclude cancellations and denied commands. Repeating the refresh is safe.
A completed snapshot survives restart and remains fixed until the next refresh.

## Independent checks

1. Restore the carried held order. A receives final shipments and cancellations
   in v1. Ship a separate order as the W9 boundary. Release and partially ship
   the carried order. Cancel a draft. Nobody receives the partial shipment.
2. Check denied operator access. Build twice. Check the exact two shipment
   facts, absence of history for the filtered shipment, unchanged attempt IDs,
   unchanged balance and zero additional HTTP attempts. Restart.
3. Explicitly enroll B on v2 for all shipments after the first shipment.
   This is the only request for history. Match its one historical notification
   to the previously unwitnessed ID in the register. Finish the carried order.
   Both recipients must get that new shipment once. The register stays frozen.
4. Repeat the refresh. Require all three facts with original IDs and balances.
   Verify no changes to attempt history, no extra HTTP attempts on either
   receiver and a quiet restart with the final snapshot intact.

The fixture has one host, settled deliveries and no concurrent writes during
a refresh. It checks a bounded register and retains W9's observation deadlines.
It does not test concurrent builders, retention expiry or loss of source data.
