# W10 · Silent internal reconstruction

The [contract](task.md), [independent grader](qualify_rebuild.py) and
[oracle tests](test_rebuild.py) were frozen at `4384b1f9c`. All three
[W9 references](../replay/README.md) returned 404 at the first operator
probe, which expected a configured but unauthenticated request to return
401. This establishes a missing route. It says nothing about whether the
applications already retained the necessary facts.

## What the check proves

The operator rebuilds a durable shipment register from committed history.
The first build includes a partial shipment which no customer received.
A second build and a restart must preserve its ID. Only then does B
explicitly enroll for replay under W9. B's signed delivery supplies an
independent witness for that ID. Completing the order changes the live
balance to zero. Until the next refresh, the snapshot still shows one unit
outstanding. After refresh it includes both balances and both distinct IDs.

| Observation | A, final shipments and cancellations | B, all shipments after enrollment boundary |
|---|---|---|
| Separate shipment used as boundary | 1 | 0 |
| Partial shipment before enrollment | 0 | 0 |
| Draft cancellation | 1 | 0 |
| Three internal refreshes combined | 0 | 0 |
| Explicit enrollment | 0 | 1 historical partial |
| Live completion | 1 | 1 |
| Final restart | 0 | 0 |

These are raw HTTP attempts. The grader also compares the operator's
attempt histories and the independently retained inboxes across refreshes.
The [controls](check_rebuild.py) drop the partial, resend an acknowledged
shipment during refresh, and invent a stable replacement ID for the partial.
They fail `register/count`, `rebuild/send` and `replay/identity` respectively.
With the operator credential omitted, both routes were unavailable on all
three healthy hosts.

## Application responsibilities

| Reference | Source of committed shipments | Net code lines | Added decisions |
|---|---|---:|---:|
| [Conventional C#](conventional.patch) | Read historical shipment rows, including those with no pending recipient. | 40 | 2 |
| [Cohesive](cohesive.patch) | Project the original ID and typed shipment fact from `ReadHistoryAsync`. | 32 | 1 |
| [Alchemy](alchemy.patch) | Read the retained shipment facts from each member aggregate through its existing runtime. | 26 | 4 |

All three reuse operator authorization and replace a bounded JSONB snapshot
in one upsert. Both C# counts include the [common endpoint and storage
change](operations.patch). The [counts](complexity.csv) follow the
[W2 method](../subscriptions/README.md#application-complexity). This is a
reference implementation comparison. There were no model sessions or token
measurements.

### Cohesive history reader

The application selects the event and defines the register row. The common
C# endpoint saves the result only after enumeration succeeds.

```csharp
async ct => await store.ReadHistoryAsync(shipping.Shipped)
    .Select(e => new ShipmentEntry(e.Id.Value, e.Fact.OrderId, e.Fact.Quantity, e.Fact.Remaining))
    .ToListAsync(ct)
```

The SDK fixes an upper bound, reads retained direct-command commits in
pages, checks authority and partition, and decodes the exact event revision.
The event handle includes shipments with no recipients. The reader neither
registers a subscriber nor advances delivery progress. A caller wanting a
restricted history can pass a subscription with `After` and `Where` instead.

The original W10 implementation at `b1b5d6d06` paged through the outbox and
decoded envelopes in the application. Its 45 net new production lines and
six additional decisions fell to 32 and one. Separately, the reusable SDK
change added 57 net production lines across three C# files. Its 430 selected
tests passed on PostgreSQL 17, including a read that excluded a concurrent append
between pages. Only the Cohesive package pin and application changed.
The other two application digests, W9 starters and W10 oracle are unchanged.

The [results](results.json) include a fresh reconstruction, fault controls,
the no-credential probes and inherited W1–W9 checks on the W10 sources.
All three passed both reconstructions and the cumulative suites, including
310 lifecycle checks per reference. The 24 Python tests and five native
Alchemy tests also passed.
The test uses a small, settled history. It does not establish a consistent
cross-order snapshot under concurrent writes, unbounded storage capacity,
or a delivery guarantee outside the observed schedules.

## Reproduction

Use [W9 setup](../replay/README.md#reproduction) with its exact SDK feed.
Keep `parents` pointing to the original W2 archive root. Set `w9` to the
three reconstructed W9 trees and choose a fresh path for `w10`. Set
`reader_feed` to the W10 local feed. It contains 23 packages and their
dependency manifest. Use the [W3 packaging recipe](../signing/README.md#reproduction)
with revision `69646b81177ab675f837ebef24ad35da88f86878` and version
`0.1.0-eval.69646b81`. Repacking may change the archive hashes. Preparation
requires the manifest recorded in the evidence.

```sh
r="$w/rebuild"
w10="$scratch/w10"
mkdir -p "$w10"
python3.11 "$r/test_rebuild.py"
python3.11 "$r/prepare_rebuild.py" cohesive "$w9/cohesive" "$w10/cohesive" --feed "$reader_feed"
for arm in conventional alchemy; do
  python3.11 "$r/prepare_rebuild.py" "$arm" "$w9/$arm" "$w10/$arm"
done
for arm in conventional cohesive alchemy; do
  python3.11 "$r/qualify_rebuild.py" "$arm" "$parents/$arm" "$w10/$arm" "$w10/$arm-initial.json"
done
python3.11 "$r/check_rebuild.py" "$parents" "$w10" "$w10/controls"
```

For the negative baseline, give the grader the W9 application directly.
For the repeat, prepare a fresh tree and run the W10 grader again.
For inherited checks, run the W9 qualification loop and credential checks
with the W10 trees as applications, keeping the original archive root.
Use W9's fault controls on the pinned W9 trees and W10's on the W10 trees.
