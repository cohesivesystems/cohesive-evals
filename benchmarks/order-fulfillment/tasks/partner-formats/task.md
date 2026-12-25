# Bring a second partner's carton orders into the warehouse

A second partner reports quantities in cartons. Show its new orders and
amendments alongside the [existing feed](../partner-recovery/task.md).
An external number can belong to both partners. Keep each order's local ID,
history, original push receipt and reservation separate. Apply the same
revision rules and stock checks in individual units. Existing orders and
saved progress must survive the upgrade and later restarts.

When configured, poll the second site at `CartonFeed__Url` with the trusted
partner identity `CartonFeed__Partner` and interval `CartonFeed__IntervalMs`.
The existing site and settings stay in effect. Each site has its own tokens.
Never trust identity or actor fields in a record.

The second site accepts a read-only `POST /changes` with JSON and no query
string. Send exactly `{"after":null}` initially and then replace null with
the previous opaque continuation. A successful response looks like this.

```json
{
  "changes": [
    {"number":"ext-17","version":2,"item":"sample-stock",
     "pack":{"cartons":2,"unitsPerCarton":2}}
  ],
  "continuation":"next+/=&"
}
```

Here the order now requests four units in total. Pack sizes may vary by
record. An empty list repeats the current token and means keep polling.
A page can repeat previous records. Only advance when all changes are safe.
Continue serving the original partner while this source is idle. With no
second site configured, preserve the original behavior.

All records are valid, quantities are positive, the products fit in 32 bits
and stock covers the requested changes. The second site has no archive.
