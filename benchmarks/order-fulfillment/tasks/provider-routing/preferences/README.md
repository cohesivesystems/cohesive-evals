# P2 · Honor customer preferences within a warehouse

[Product request](task.md) · [Behavioral checks](verify_preferences.py) · [P1 history](../README.md)

A customer prefers South. Warehouse A permits it, B only permits North.
A accepts the order, South commits, and the response is lost. The application
restarts at B with the order removed from the customer directory and a changed
preference. It must find the reservation and return the stock at South. Sending
the same key to North could create a second hold.

These are development references on the cumulative cancellation path from
[#520](https://github.com/cohesivesystems/cohesive-evals/pull/520). Each starts
from its own hash-checked application and historical database, search and
provider handoff. No author sessions, SDK upgrades or changes to inherited grades.

## Results

| Reference | Application diff | P2 commitments (North / South) | Retained cancellation races (cancel / admission won) | Provider JSON fields |
|---|---|---|---|---|
| [Conventional C#](conventional-results.json) | [2 files, +15/−3](conventional.patch) | 8 / 3 | 8 / 0 | [Observed](conventional-wire.json) |
| [Cohesive](cohesive-results.json) | [3 files, +30/−8](cohesive.patch) | 8 / 3 | 4 / 4 | [Observed](cohesive-wire.json) |
| [Alchemy Domain](alchemy-results.json) | [1 file, +18/−4](alchemy.patch) | 8 / 3 | 3 / 5 | [Observed](alchemy-wire.json) |

Totals include two North commitments from before P1. The grader checks each
order, original key, payload and opaque receipt, including lookups that did
not create a commitment. Each arm passed the two forced orderings, both lost
replies, two additional kills and eight concurrent rounds. The race mix is
schedule-dependent. Line counts exclude fixtures and show only the incremental
application changes. Neither measure establishes a winner.

## What changed

All three references read the same trusted startup snapshot. There is no
customer column on the parent order. OrderCustomers models a directory supplied
by the host. Each application resolves eligible overrides once and supplies a
candidate destination when accepting a new reservation. Existing intent wins
on replay even if the candidate has changed.

- Conventional C# uses a frozen map of provider names. Only the insert supplies
  the choice. The existing PostgreSQL row drives subsequent delivery.
- Cohesive resolves each allowed name to a typed RequestDestination through
  RequestProviders. The service binds the pinned identity into the existing
  atomic creation Process. Its receipt transitions and delivery workers stay
  unchanged. The [offline probe](probe.patch) exercises both actual catalogs,
  reservation and release eligibility, a late receipt and rejection of stale
  evidence using the same declarations.
- Alchemy validates the configuration with Effect Schema, supplies the
  selected provider to Reserve and retains it in Requested. Neither policy
  delivery nor the repaired startup and cancellation recovery paths change.

Cohesive still leaves preference resolution to application code. The SDK's
[IntegrationSelection](https://github.com/cohesivesystems/cohesive/blob/ec0fd873/src/Cohesive.Integrations/IntegrationSelection.cs)
uses published profiles, connections, layers and grants. The existing
RequestProviders catalog binds keyed HTTP clients directly. P2 needs a soft
preference over a mandatory set of permitted choices. Before adding a second
selection abstraction, test whether P3 service capabilities can constrain
those same candidates and produce a reason when none qualify.

## Independent evidence

* At A, two customers have opposite preferences. Three other orders cover
  missing identity, absent preference and a retired provider. Extra body fields
  attempt to override the directory. B excludes South for a new order from the
  same customer. The changed A snapshot then exercises the opposite default
  and a different permitted preference.
* Four clients submit each order. Forced reply loss and a process kill test
  whether a pending preference survives a new warehouse, changed policy and
  removed directory entry. The original South receipt must be recovered before
  cancellation. North must see no release attempt. The original warehouse
  pages, physical versions, stock and reviews must survive.
* All three unchanged parents committed at North on the first allowed South
  preference. A [separate broken copy](challenge.json) that accepted every
  connected provider committed at South when B prohibited it. Both controls
  require a specific wrong-account observation. A timeout alone cannot pass.
* A [separate replay](wire.py) records distinct field names before each
  provider parses the POST. Reservations contain only orderId, quantity and
  sku. Releases contain only orderId and reservationReference. This observes
  JSON fields, without auditing all transport metadata.
* The first conventional setup reached a Python argument collision between
  the expected account and a forged provider field. Making the expected
  argument positional fixed the harness. The schedule and expectations from
  commit 3e6cbb21c were unchanged. All reported runs use the corrected grader.

## Reproduction

Use the original [conventional output](../compensation/README.md), the
[Cohesive Subjects replay](../compensation/subjects/README.md) and the
[Alchemy recovery replay](../compensation/alchemy-recovery/README.md).
Each application and handoff must match the recorded digests. Use a fresh
output directory for each run.

```sh
export PYTHONPATH="$PWD"
p=benchmarks/order-fulfillment/tasks/provider-routing
m="$p/preferences"
python3.11 "$m/qualify_preferences.py" conventional "$scratch/return-conventional/work" \
  "$scratch/p1-conventional" "$scratch/p2-conventional"
python3.11 "$m/qualify_preferences.py" cohesive "$scratch/subjects/work" \
  "$scratch/p1-cohesive" "$scratch/p2-cohesive"
python3.11 "$m/qualify_preferences.py" alchemy "$scratch/return-alchemy-recovery/work" \
  "$temp/run/routing" "$scratch/p2-alchemy"
python3.11 "$m/challenge.py" "$scratch/p2-conventional" "$scratch/p2-cohesive" \
  "$scratch/p1-conventional" "$scratch/challenge.json"
for arm in conventional cohesive alchemy; do
  handoff="$scratch/p1-$arm"
  if [ "$arm" = alchemy ]; then handoff="$temp/run/routing"; fi
  python3.11 "$m/wire.py" "$arm" "$scratch/p2-$arm" "$handoff" "$scratch/$arm-wire.json"
done
python3.11 -m unittest discover -s "$p"
```
