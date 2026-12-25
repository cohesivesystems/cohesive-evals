# P4 · Recover a lost alternate receipt with the first provider offline

The first provider refuses an order permanently. The alternate accepts it,
but its reply never arrives. An operator takes the first provider offline.
The caller must still be able to recover the receipt and cancel the order.

## Independent check

The [new schedule](verify_offline.py) uses the original P4 providers, public
API and restored ledgers. It requires a recorded refusal before crossing to
South. South commits and drops its reply. The verifier confirms Pending,
replay and conflict, then kills the application. Before restart it makes North
return 503 for every reservation request, restores South lookup and changes
the admission rules to exclude South for that order.

Recovery must start with a keyed South lookup. The verifier requires the
original reference, one new hold, a release at South, no North reservation
or release calls during recovery, and preserved warehouse data. A timeout
or build failure cannot satisfy the negative control.

| Application | Observed after restart | Evidence |
|---|---|---|
| Original conventional C# | One South GET, no North calls | [Pass](conventional.json) |
| Original Alchemy | One South GET, no North calls | [Pass](alchemy.json) |
| Original Cohesive SDK `f673f357` | Contacted North to replay its refusal, test stopped at that call | [Negative control](before.json) |
| Cohesive SDK `b4cdb08c` | One South GET, no North calls | [Replay](results.json) |

The call counts above are observations. The check permits multiple keyed
attempts and separately verifies the committed effects. The original
[P4 evidence](../README.md) remains unchanged.

## Application change

The [SDK](https://github.com/cohesivesystems/cohesive/pull/1258) binds
the [same decision](../cohesive.patch) to a compiled Process. The application
keeps the original C# code, admission transaction, refusal predicate and
receipt projections. It upgrades the packages and applies [one migration](migrate.sql).

```sql
ALTER TABLE partner_reservations ADD COLUMN IF NOT EXISTS delivery_fallback text;
```

The worker commits the verified refusal under its row version before the
next account can be claimed. It clears the checkpoint with the terminal
entity transition. If the worker dies **before** committing a refusal,
it must reconcile that account first. Offline recovery cannot resolve an
unknown outcome. The original P4 schedule still tests this distinction
by losing the first refusal reply, as well as losing a primary success.

## Reproduce

Use the original [P4 outputs and handoffs](../README.md#reproduce) and a
fresh output directory. Each grade restores a separate database, search
snapshot and provider ledgers. The upgraded reference repeats the entire
P4 schedule, P3, P2, compensation including P1, and both offline winner
probes. Only the added schedule runs against the three unchanged trees.

```bash
set -e
export PYTHONPATH="$PWD"
p=benchmarks/order-fulfillment/tasks/provider-routing
d="$p/fallback/durable"
for arm in conventional cohesive alchemy; do
  handoff="$scratch/p1-$arm"
  if [ "$arm" = alchemy ]; then handoff="$temp/run/routing"; fi
  python3.11 "$d/verify_offline.py" "$arm" "$scratch/p4-$arm/work" "$handoff" "$scratch/offline-$arm.json"
done
feed="$scratch/b4cdb08c"
gh release download eval-sdk-b4cdb08c --repo cohesivesystems/cohesive --dir "$feed"
python3.11 "$d/qualify_durable.py" "$scratch/p4-cohesive/work" "$scratch/p1-cohesive" "$feed" "$scratch/durable"
python3.11 -m unittest discover -s "$p"
```
