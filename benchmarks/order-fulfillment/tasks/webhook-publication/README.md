# W1 · Customer shipment webhooks

[Task](task.md) · [W2 customer subscriptions](subscriptions/README.md) · [Webhook sequence](../../sequences/HISTORY-AND-INTEGRATIONS.md) · [Issue 405](https://github.com/cohesivesystems/cohesive-evals/issues/405)

This reference qualification branches from repaired v1 remainder. Each application starts from its own database with the same held order, one previous shipment and two outstanding units. The C# hosts use the existing remainder archives. Native Alchemy builds the sealed transfer-03 source, checks recovery of a failed SQL mirror and carries forward an actual partial shipment. No P-series provider logic enters these hosts.

## Observations

[SDK replay results](subscription-results.json) use the [typed subscription prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-10b9304c). The conventional and Alchemy source digests and all three database digests match the [original run](results.json) at `515cfdae4`. Each application passed 310 inherited checks. Each recorded three attempts, two distinct customer commits, no notification on rollback and a quiet final restart. Each deterministic schedule followed its forced order. In the nine races, shipping won all three on Alchemy and cancellation won all six on C# hosts. Both outcomes are valid. Only successful shipments produced notifications. All four broken controls failed at the intended assertions.

The previous typed replay at `634e222fb` used SDK `e4781078`. The new replay updates the SDK packages and lockfile while keeping the C# sources, grader and restored databases fixed.

### Replacing the manual publisher

The upgrade check runs both shipments with the original Cohesive application, kills it while the customer's reply is withheld and runs the replacement on that same database and receiver. The SDK retried the first delivery with the original identity and body, then delivered the second. Both were acknowledged and the next restart was quiet.

The original command used an implicit event name. Its stored identity includes the canonical entity shape prefix. An initial replacement declared `example/order/events/shipment-notice`. That version passed same-binary qualification but failed `customer/recovered` during upgrade. The reader treated the older events as unrelated and advanced its cursor. The corrected reference pins `shape.entity.example/order/events/shipment-notice` at revision 4 and retains the subscriber name `customer`. Both checks used fresh restores. Correcting a declaration cannot itself recover records already skipped by an advanced cursor.

## Who owns the work

| Responsibility | [Conventional](conventional.patch) | [Cohesive](cohesive.patch) | [Native Alchemy](alchemy.patch) |
|---|---|---|---|
| Commit | Insert the notice alongside the order update in the existing Npgsql transaction | Declare a typed event on the machine-bound ship command. The command store commits state, receipt and emissions together | Commit a Shipped event with a new identity. Replay retains pending notices in the aggregate |
| Identity | PostgreSQL assigns a UUID to each outbox row | Reuse the SDK emission ID. Each accepted ship invocation has its own command key | Assign a UUID at the command boundary and preserve it in the event. Older events have no ID |
| Acknowledgement | Delete the individual outbox row after 204 | The SDK advances the order cursor when every matching delivery in the commit receives HTTP 204 | A Domain policy calls the customer. A Confirm command records Delivered |
| Replacement | Read outstanding rows in position order | The hosted subscriber resumes from the durable cursor | Sweep registered orders on startup to resume pending events without waiting for a killed policy lease |
| Transport | [Application HTTP sender](ShipmentCustomer.cs) | Declare the destination and public JSON projection with `ToWebhook` | ExternalSystem with a Fetch implementation. Startup recovery reuses the same sender |

Cohesive's transition expressions read the original state. The first implementation emitted the old balance and failed the independent amount check. The corrected command uses a single `Let` value for both the write and event. The typed reference uses the same event handle in the command and the subscription.

```csharp
var webhook = shipping.Ship.Subscribe("customer", shipping.Shipped)
    .ToWebhook(new Uri(destination), (eventId, fact) => new
    {
        eventId, fact.OrderId, fact.Quantity, fact.Remaining
    });
builder.Services.AddPostgresWebhook(webhook, sp => sp.GetRequiredService<FulfillmentBackend>().Shipments);
```

The application still opens its command store, specifies the authority and partition, authorizes the command and declares the outcome mappings. The SDK projects the typed receipt, filters and decodes committed events, and handles the HTTP attempts and cursor. An unacknowledged event can cause the entire commit to be delivered again. The receiver deduplicates by emission ID. Keep projections stable across worker replacements.

### Upgrading the subscriber

Stop the old reader before deploying the replacement. Older versions do not take the new PostgreSQL lease. Verify the original event contract, customer URL and acknowledgement status before binding an existing cursor for the first time. The store preserves the position and records a binding fingerprint. A second active reader or a different binding under the same name fails at startup. Changing the name starts a new cursor and can replay retained events.

The hosted reader retries transient database failures from durable progress. A permanent fault after startup stops that reader and leaves the command API running. Monitor reader errors independently of API health. The SDK tests cover these cases separately from the W1 customer checks.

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
for rev in 147e7120 10b9304c; do
  gh release download "eval-sdk-$rev" --repo cohesivesystems/cohesive --dir "$scratch/$rev"
done
python3.11 "$w/prepare_webhooks.py" conventional "$scratch/conventional" --pair "$scratch/pair"
python3.11 "$w/prepare_webhooks.py" cohesive "$scratch/cohesive" --pair "$scratch/pair" \
  --previous "$scratch/147e7120" --feed "$scratch/10b9304c"
python3.11 "$w/prepare_webhooks.py" alchemy "$scratch/alchemy"
python3.11 "$w/test_webhooks.py"
for arm in conventional cohesive alchemy; do
  python3.11 "$w/verify.py" "$arm" "$scratch/$arm" "$scratch/$arm/work" "$scratch/$arm.json"
done
python3.11 "$w/controls.py" "$scratch/conventional" "$scratch/cohesive" "$scratch/alchemy" "$scratch/controls"
```

Each output records source and database digests. A fresh native archive includes newly generated event identities and timestamps. Compare the sealed native source and required outcomes across runs. HTTP attempts and race winners can vary.

To exercise the manual-to-SDK upgrade, keep the same scratch directory and prepare the original sender from its frozen revision. The checker verifies its full source digest before running either binary.

```sh
git worktree add --detach "$scratch/previous" 515cfdae4
gh release download eval-sdk-51d3844b --repo cohesivesystems/cohesive --dir "$scratch/51d3844b"
old="$scratch/previous/benchmarks/order-fulfillment/tasks/webhook-publication"
python3.11 "$old/prepare_webhooks.py" cohesive "$scratch/manual" --pair "$scratch/pair" \
  --previous "$scratch/147e7120" --feed "$scratch/51d3844b"
python3.11 "$w/verify.py" cohesive "$scratch/cohesive" "$scratch/cohesive/work" \
  "$scratch/upgrade.json" --upgrade-from "$scratch/manual/work"
git worktree remove "$scratch/previous"
```
