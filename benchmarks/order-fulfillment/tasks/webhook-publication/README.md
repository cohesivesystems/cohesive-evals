# W1 · Customer shipment webhooks

[Task](task.md) · [Webhook sequence](../../sequences/HISTORY-AND-INTEGRATIONS.md) · [Issue 405](https://github.com/cohesivesystems/cohesive-evals/issues/405)

This reference qualification branches from repaired v1 remainder. Each application starts from its own database with the same held order, one previous shipment and two outstanding units. The C# hosts use the existing remainder archives. Native Alchemy builds the sealed transfer-03 source, checks recovery of a failed SQL mirror and carries forward an actual partial shipment. No P-series provider logic enters these hosts.

## Observations

[Recorded results](results.json) for each application include three HTTP attempts, two unique customer commits, no leaked notification on rollback and no activity during the final restart check. Each passed all 310 inherited observations. The supplemental check found zero notifications in every cancel-first schedule and one in every ship-first schedule. In the nine races, shipping won once on Alchemy and cancellation won the other eight. Race frequency has no score. All four broken variants failed at their intended assertions.

## Who owns the work

| Responsibility | [Conventional](conventional.patch) | [Cohesive](cohesive.patch) | [Native Alchemy](alchemy.patch) |
|---|---|---|---|
| Commit | Insert the notice alongside the order update in the existing Npgsql transaction | Declare a typed event on the machine-bound ship command. The command store commits state, receipt and emissions together | Commit a Shipped event with a new identity. Replay retains pending notices in the aggregate |
| Identity | PostgreSQL assigns a UUID to each outbox row | Reuse the SDK emission ID. Each accepted ship invocation has its own command key | Assign a UUID at the command boundary and preserve it in the event. Older events have no ID |
| Acknowledgement | Delete the individual outbox row after 204 | Return true to advance the named subscription cursor for the order | A Domain policy calls the customer. A Confirm command records Delivered |
| Replacement | Read outstanding rows in position order | SubscribeAsync resumes from retained acknowledgements | Sweep registered orders on startup to resume pending events without waiting for a killed policy lease |
| Transport | [Shared HTTP sender](ShipmentCustomer.cs) | Same C# sender | ExternalSystem with a Fetch implementation. Startup recovery reuses the same sender |

Cohesive's transition expressions read the original state. The first implementation emitted the old balance and failed the independent amount check. The corrected command uses a single Let value for both the write and event. The application still binds a dedicated command store, projects the public command response, decodes the envelope and runs a hosted subscriber. The typed MapEntityApi route in the parent did not expose the direct command's event catalog and outbox. Reusing its declared response mappings on that path is a potential SDK improvement.

## Checks and limits

The [customer](receiver.py) logs attempts and commits the first body for each key before responding. It withholds replies through two equal shipments, survives the sender kill and acknowledges retries on the replacement. The [grader](verify.py) verifies both payloads, header identity and a quiet restart. It injects a deferred database error on a separate restore. The trigger watches the order update on C# and the authoritative event insertion on Alchemy. A nontransactional sequence witnesses the abort. The Alchemy SQL mirror can fail after an event is already committed.

The W1 contract, customer and core grader were committed in `b5daf927b` before the reference edits. A supplemental assertion subsequently compares customer effects with the shipments that succeeded in each inherited cancellation schedule. The original remainder oracle independently checks each serial or racing outcome. [Four controls](controls.py) must fail at specific behavioral checks. A broken build or setup failure cannot satisfy them.

These are developer references with one customer, one active application instance and a synthetic HTTP destination. The fixture tests a bounded quiet interval and a process kill while an acknowledgement is missing. Customers must deduplicate. This does not establish exactly-once transport, long-term retention, HTTP compatibility for every malformed request, ordering across deliveries or production-scale behavior. No author sessions or comparative timing claims.

## Reproduction

Run from the repository root using the existing fulfillment dependencies, local NuGet cache, Python 3.11 and Docker. Supply a lock-compatible cached Node image using `--image` on the Alchemy preparation command to skip the image build. The two feeds have different package sets. The A1 helper checks the repaired parent before the fixture-only field is removed and the SDK feed is replaced.

```sh
set -eu
tasks="$PWD/benchmarks/order-fulfillment/tasks"
w="$tasks/webhook-publication"
scratch=$(mktemp -d)
python3.11 "$tasks/build.py" "$scratch/pair"
for rev in 147e7120 51d3844b; do
  gh release download "eval-sdk-$rev" --repo cohesivesystems/cohesive --dir "$scratch/$rev"
done
python3.11 "$w/prepare_webhooks.py" conventional "$scratch/conventional" --pair "$scratch/pair"
python3.11 "$w/prepare_webhooks.py" cohesive "$scratch/cohesive" --pair "$scratch/pair" \
  --previous "$scratch/147e7120" --feed "$scratch/51d3844b"
python3.11 "$w/prepare_webhooks.py" alchemy "$scratch/alchemy"
python3.11 "$w/test_webhooks.py"
for arm in conventional cohesive alchemy; do
  python3.11 "$w/verify.py" "$arm" "$scratch/$arm" "$scratch/$arm/work" "$scratch/$arm.json"
done
python3.11 "$w/controls.py" "$scratch/conventional" "$scratch/cohesive" "$scratch/alchemy" "$scratch/controls"
```

Each output records source and database digests. A fresh native archive includes newly generated event identities and timestamps. Compare the sealed native source and required outcomes across runs. HTTP attempts and race winners can vary.
