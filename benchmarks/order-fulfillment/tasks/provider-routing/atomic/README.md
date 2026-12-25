# Atomic partner admission on the P1 SDK

[Admission.cs](Admission.cs) replaces imperative repository admission and both HTTP
handlers. [Host and migration changes](binding.patch) reuse the same FulfillmentDomain
instance as the order host. This step keeps P1 behavior, including how a duplicate
is compared. [The next step](../race/task.md) changes the cancellation rule.

The service supplies the order ID, trusted partition, validated SKU and quantity,
and a newly pinned candidate destination. The Process reads the order first, then
the existing intent. PostgreSQL locks the existing order until the transaction
ends. The second caller sees the winner under read committed even when the
reservation was initially absent. Equality covers the requested SKU and quantity.
A retry cannot replace the provider, key or receipt. Only the create transition
can install a fresh intent and it initializes an empty receipt.

The same PostgreSQL registration supplies both Process participants, the authorized
status projection and the existing DeliverFrom worker. HTTP to a provider runs
after local commit. The order backend retains its existing schema registration.
Its strict schema initialization rejects the extra lease and attempt columns on
the delivery table, so that table remains migration-managed. The application
reuses the fixture's fixed local grants. This does not test real authentication.

## Development observations

* A typed PointRead on a previously accepted row returned 500 with a binary SKU.
  The pinned PostgreSQL adapter deserializes the whole locked entity using the
  default byte policy. The repeatable upgrade encodes the original UTF-8 bytes as
  lowercase hex text. This costs a table rewrite and twice the logical SKU bytes.
  The underlying SDK opportunity is explicit binary projection on typed point reads.
* A property converter ran during internal model projection as well as HTTP
  serialization. The independent provider caught a hex SKU in the first revision.
  A provider-only converter now decodes once. The later race checks include an
  embedded NUL and a non-ASCII character, a replay and a distinct prefix.
* [Results](results.json) use the same handoff and evaluation SDK as [the first
  replay](../replay/README.md). Both wrong-provider controls failed at their named
  assertions. This is a reference change with no new authoring sessions.

## Reproduce

From the repository root use the original pending handoff and the replay reference
produced by the preceding step. The runner verifies the application and migration
before applying this change. Each case gets its own clean restore.

```sh
p=benchmarks/order-fulfillment/tasks/provider-routing
PYTHONPATH=. python3.11 "$p/atomic/qualify_atomic.py" \
  "$scratch/replay/reference" "$scratch/p1-cohesive" "$scratch/atomic"
```
