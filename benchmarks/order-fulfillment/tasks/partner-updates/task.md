# Keep partner orders current

A partner now publishes new and amended orders throughout the day. Warehouse
operators need them to appear automatically, even when no one has the console
open. Keep accepting the original submissions and showing their history.

## Feed

When configured, poll the partner's `GET /orders` at the supplied interval.
The host supplies the base URL, partner identity and interval in milliseconds
as `PartnerFeed__Url`, `PartnerFeed__Partner` and `PartnerFeed__IntervalMs`.
Without a feed the application behaves as before. The test provider runs
inside the isolated warehouse network.

Omit the cursor on the first request. A successful page looks like this.

```json
{
  "orders": [
    {"externalId":"ext-17","revision":2,"sku":"sample-stock","quantity":3,
     "publishedAt":"2026-01-04T09:00:00Z"}
  ],
  "nextCursor":"batch+q/7=="
}
```

Follow each returned cursor exactly as a single URL-encoded `cursor` query
parameter. The feed can overlap pages and publish different records at the
same time. An empty page repeats the cursor. Poll it again on the next interval.
Publication time orders deliveries only. The configured partner owns the feed.
Ignore untrusted identity hints in a record.

## Warehouse behavior

- Match an order by partner and external ID across push and pull. Keep one
  local order and one reservation. A different partner can use the same ID.
- A new order starts at revision 1 under the existing submission rules.
  A higher revision replaces the requested quantity on that same submitted
  order. Update remaining units and the reservation together. Debit or return
  only the difference. All amendments here keep the SKU and fit available stock.
- Ignore older revisions and identical deliveries without editing the order,
  reservation, stock or activity. The original POST still returns its original
  receipt on an exact retry and 409 for changed content at that revision.
- The console's existing origin lookup returns the latest accepted revision.
  Preserve the original opening and expose quantity edits in history. Record
  the partner as actor and `partner` as source. Use `submit-order` on creation
  and `amend-order` for edits. Correlate each edit and its stock adjustment
  with one change ID. Keep the existing access rules.

This feed contains valid records for one partner and no operator edits or
shipments during amendments. Historical backfill, process crashes, invalid
records and manual overrides are separate requests.
