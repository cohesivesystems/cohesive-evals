# P3 · One provider must handle the whole order

[Contract](task.md) · [Independent checks](verify_capabilities.py) · [P2 parents](../preferences/README.md)

A customer prefers South, but only North can seal an order. A second order
needs refrigeration, which only South can provide. An order needing both
must wait until one permitted provider offers both services. The application
can reject new work without preventing recovery of already accepted work.

The contract, executable schedule and predecessor check were frozen together
at `20be27f4e` before SDK and reference changes. Each development reference
starts at its own P2 digest and original cold handoff. No authoring sessions
or changes to historical grades.

## What each application owns

| Reference | Trusted inputs and choice | Where an ineligible new admission stops |
|---|---|---|
| [Conventional C#](conventional.patch) | Filter permitted names with `All` and sort eligible choices stably by preference. Cache the decisions at startup. | The insert requires a non-null destination. Read back any matching intent before reporting a conflict. |
| [Cohesive](cohesive.patch) | Bind ordered offers to the existing request catalog and cache `Choose` results by order. | The service passes an empty identity when no account qualifies. The atomic Process checks the prior intent before rejecting an empty identity. The creation transition never persists the sentinel. |
| [Alchemy Domain](alchemy.patch) | Decode the settings with Effect Schema and select from the allowed set with `every` at request time. | The decision checks existing intent before rejecting a null candidate. Only an accepted new command records a Requested event. |

The [SDK change](https://github.com/cohesivesystems/cohesive/pull/1256) binds
trusted offers to exact provider accounts. The host still supplies warehouse
permissions, customer preferences and service requirements. The SDK compares
service names ordinally and reports missing services per permitted destination.
An empty permission set denies all. The application uses the selected
destination and retains the existing key format for both reserve and release.

```csharp
var policy = providers.Selection([
    new("North", ["sealed"]),
    new("South", ["chilled"])
]);
var decision = policy.Choose(["chilled", "sealed"], preferred: "South");
// No destination. North lacks chilled and South lacks sealed.
```

The policy makes no network calls. A timeout after a possible commit still
requires reconciliation at the original provider. The evidence in a new
selection decision is transient. Recording a historical explanation and
responding to an outage are separate tasks.

## Qualification

Each schedule restores PostgreSQL, search and two independent provider
accounts. The P3 run creates eight orders. Three succeed immediately, one
loses a committed reply, two become admissible after reconfiguration and
two remain absent. With two inherited North commitments, this yields five
at North and three at South. The interrupted reservation is recovered at a
warehouse that excludes South and later released at South after it loses
its capabilities. Attempts can outnumber commitments.

| Application | P3, P2 and retained cancellation | Provider POST field observation |
|---|---|---|
| Conventional | [Results](conventional-results.json) | [Fields](conventional-wire.json) |
| Cohesive | [Results](cohesive-results.json) | [Fields](cohesive-wire.json) |
| Alchemy | [Results](alchemy-results.json) | [Fields](alchemy-wire.json) |

The retained checks include lost reserve and release replies, worker
replacement, eight cancellation races and the original P1 routing checks.
A separate run records distinct JSON field sets on both accounts. It
does not inspect headers. The schedule checks both attempted and committed
keys, without assuming one transport call per reservation.

Each unchanged P2 application committed the first order at the wrong
provider. The [additional control](challenge.json) substitutes any-service
matching on a disposable conventional copy. All four callers received 202
instead of the required 409. The control also records the application
identity used for the offline Cohesive check. That probe builds both real
provider configurations, checks refusal and fallback, then exercises reserve
and release eligibility, late confirmation and receipt retention.

## Reproduction

Use the exact [P2 outputs](../preferences/README.md#reproduction) and the
same handoffs. Put all assets of the [evaluation prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-eb5d7057)
in a single directory. The driver checks the manifest and each package
before relocking offline. Use a fresh output root and Python 3.11.

```bash
set -e
export PYTHONPATH="$PWD"
p=benchmarks/order-fulfillment/tasks/provider-routing
g="$p/capabilities"
feed="$scratch/eb5d7057"
gh release download eval-sdk-eb5d7057 --repo cohesivesystems/cohesive --dir "$feed"
for arm in conventional cohesive alchemy; do
  handoff="$scratch/p1-$arm"
  if [ "$arm" = alchemy ]; then handoff="$temp/run/routing"; fi
  args=()
  if [ "$arm" = cohesive ]; then args=(--feed "$feed"); fi
  python3.11 "$g/parent.py" "$arm" "$scratch/p2-$arm/work" "$handoff" "$scratch/$arm-control.json"
  python3.11 "$g/qualify_capabilities.py" "$arm" "$scratch/p2-$arm/work" "$handoff" \
    "$scratch/p3-$arm" "$scratch/$arm-control.json" "${args[@]}"
  python3.11 "$g/challenge_capabilities.py" observe "$arm" "$scratch/p3-$arm" "$handoff" "$scratch/$arm-wire.json"
done
python3.11 "$g/challenge_capabilities.py" challenge "$scratch/p3-conventional" "$scratch/p3-cohesive" \
  "$scratch/p1-conventional" "$scratch/p3-challenge.json"
python3.11 -m unittest discover -s "$p"
```

Tests check the committed evidence. Compare a new run by commitments and
named obligations. Call counts and the mix of legal race winners can vary.
