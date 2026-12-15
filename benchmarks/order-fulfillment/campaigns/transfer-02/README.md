# Cohesive fulfillment restart

[Tracking #262](https://github.com/cohesivesystems/cohesive-evals/issues/262) ·
[First cohort](../transfer-01/README.md) ·
[Published tools and SDK pairing](https://github.com/cohesivesystems/cohesive-evals/pull/260) ·
[SDK coordination](https://github.com/cohesivesystems/cohesive/issues/788#issuecomment-7720397077)

The [second plan](../../../../experiments/fulfillment-transfer-v2.json) freezes the
published a84bf476 service SDK and c15ad4ae discovery tools. This is the
candidate from [#822](https://github.com/cohesivesystems/cohesive/pull/822).
It is a specific release stack, independent of the moving main branch.
No controller receives the other cohort's generated changes. Claude is paused.

## What changes

| Condition | Starter | Author tools |
|---|---|---|
| cohesive-machine | Original lifecycle and upgraded dependencies, 945 production LOC | Local packages |
| cohesive | [Direct admission guards and assignments](guards.patch), 913 production LOC | Local packages |
| cohesive-mcp | Same guards tree and lock | Local packages, CLI and refreshable workspace MCP |

Each arm runs three Codex trajectories of four requests. Start with partial
release, carry it into cancellation, and carry both into ranked picking.
Dispatch branches from partial release. The same independent HTTP checks,
PostgreSQL archive, author image, controller and budgets apply as in transfer-01.
Check the machine versus guards pair for the cost of the explicit lifecycle.
Compare the two guard arms for the combined tooling and announcement effect.
The first cohort supplies historical context only. The machine is optional.
Holding the rest of the application constant retains most of the original code.

The isolated [discovery panel](../../../sdk-discovery/README.md) runs separately.
It has no application to export. It uses a verified package-only snapshot
with zero domain documents. Do not pool isolated and application results.

## Qualification and rerun

Preparation uses the retained first-cohort application and the published
settlement-10 inputs. Use absolute paths from the repository root. The SDK
feed contains the application package archives and dependency-manifest.json.
The settlement directory supplies host-only/cli, host-only/server and template.
Hashes, including both starters and the exporter template, must match the plan.

```sh
export PYTHONPATH="$PWD"
driver=benchmarks/order-fulfillment/tasks/driver
python3.13 "$driver/transfer_inputs.py" "$new_root" "$sdk_feed" "$settlement" --restart-from "$transfer_01"
```

A second offline preparation reproduced the pinned trees. Both starters
opened the held order, rejected a held shipment, accepted release and partial
shipping, persisted the balance across restart, rejected overshipping and
accepted exact depletion. The published MCP server served atomic-service
and indexed 27 packages in the application workspace. OfflineTransitionResult
returned a signature containing Decision. PostgresTransaction returned zero
matches with no invocation error. The author can refresh the application
snapshot after edits. Raw participant traces remain local.

The first command below spends model quota. Run one lane on a fresh root.
On resume it skips completed slots. Investigate interrupted sessions separately.
The second command checks recorded submissions and grades without model calls.

```sh
python3.13 "$driver/transfer.py" "$new_root" "$new_root" "$exec_server" codex --restart
python3.13 "$driver/transfer_report.py" "$new_root" --restart
```
