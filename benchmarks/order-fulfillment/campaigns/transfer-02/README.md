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

## Completed results

All 36 independent grades and 36 participant test commands passed. Four authors
hit their token threshold and the saved changes still passed. The [trial table](trials.csv)
retains those observations. Medians count nonblank net LOC changes and charged
tokens (uncached input and output) per attempt. Gross includes cached reads.

| Starter | Median charged | Median gross | Median production ΔLOC | Median test ΔLOC | Total charged |
|---|---:|---:|---:|---:|---:|
| Machine | 40,170 | 552,785 | 71.5 | 138.5 | 478,447 |
| Direct guards | 37,751.5 | 550,275.5 | 73 | 140.5 | 464,805 |
| Guards + CLI/MCP | 54,127 | 928,102 | 85.5 | 159 | 642,015 |

Pairing on request and repetition, direct guards saved a median 1,644.5
charged tokens and 2.5 production lines versus the machine. They cost less
in 7/12 pairs. The spread across three trajectories and the lack of a
correctness difference leave the effect uncertain. The application still
starts with 913 production lines, compared with 359 for the historical
Alchemy starter. This intervention changes only one part of that difference.

Tools increased charged tokens in 11/12 pairs versus the identical guard
starter. The paired median increases were 16,028.5 tokens and two production
lines. All 38 MCP lookup calls completed. There were 19 completed and three
failed learn calls. Tool activity comes from local session events.
Snapshot-backed CLI/MCP is a combined treatment including its instructions
and refresh workflow. There is no attribution to a specific call or tool.
The [isolated screen](../../../sdk-discovery/evidence/screen-02/README.md)
had different results on smaller tasks.

The application lane ran the nine trajectories sequentially. Model sessions
accounted for 124.1 minutes. The remaining time included builds, restores,
restarts, independent checks and participant tests. Only steps within a
trajectory share state. Future runs can overlap independent trajectories with
separate output ownership and bounded concurrency.
