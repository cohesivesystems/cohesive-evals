# Full fulfillment starter qualification

[Issue #270](https://github.com/cohesivesystems/cohesive-evals/issues/270) · [Evidence and hashes](results.json)

Both starters passed the existing four tasks with reference changes. All eight
participant test commands also passed. This is one local replay per starter.
There were no model calls, token measurements or changes to the published trial plans.

| Stage | Independent evidence per arm | Native Alchemy LOC | Compact Cohesive LOC |
|---|---|---:|---:|
| Starter | Reserve, submit, pack, restart and verify stock and order | 449 / 54 | 913 / 3 |
| Partial release | 33 checks | 460 / 69 | 947 / 269 |
| Cancel remainder | 5 scenarios | 506 / 76 | 1,071 / 476 |
| Ranked pick list | 15 checks over 120 orders | 529 / 76 | 1,123 / 628 |
| Dispatch view | 24 committed changes, two resyncs, unrelated tuple retained | 557 / 69 | 1,041 / 363 |

LOC shows total production / test source at each checkpoint, counting nonblank
lines including comments. Dispatch branches from partial release and uses the
same pre-cancellation database as remainder. Ranked follows remainder. Test
depth varies. The initial C# runner is a placeholder and the two TypeScript
read tasks inherit their parent tests. The independent graders exercise both.

## What the starters use

[Alchemy](../../conditions/alchemy-native/) overlays the raw application with
Alchemy Domain 2.0.0-beta.88 and Effect 4.2.1. Shipment decisions and history
use the native aggregate. PostgreSQL retains the catalog, inventory and
fulfillment writers. The reference cancellation updates balances and stock
in SQL. A subsequent aggregate access imports the new revision. The single
host repairs previously visited orders at startup, so startup cost grows with
that set. Events and projection writes commit separately. We forced a projection
failure after shipment and checked the repaired SQL quantity before the first
order read after restart. We also checked a later external warehouse revision.

[Cohesive](../../conditions/cohesive-compact/starter.patch) upgrades the verified
transfer-02 guard starter to [5e0d8be7](https://github.com/cohesivesystems/cohesive/pull/855).
Shipping and holds use compact commands, inferred node names and the existing
entity API. The SDK prepares PostgreSQL bindings and receipt storage. The
original API has keyless commands and fulfillment coordinates multiple entities,
so we retained its routes, policies and process. An early cancellation replay
failed during setup because an attached receipt store was incompatible with
local atomic work. The reference now binds the same tables without that
attachment for the cancellation and stock credit.

The C# references adapt the transfer-02 Cohesive Codex trial 1 submissions.
The TypeScript references adapt the native lifecycle and reuse the warehouse
queries from multi-model-preview-01. Only the qualifier applies these patches
to isolated copies. Each task uses the existing business packet and evaluator.

## Replay

From the repository root, use a new output directory, Docker, the transfer
images and the [verified transfer-02 inputs](../transfer-02/README.md).
For Cohesive supply a local NuGet feed packed at the revision above with
version `0.1.0-eval.5e0d8be7`. The driver regenerates the locks offline.

```sh
export PYTHONPATH="$PWD"
driver=benchmarks/order-fulfillment/tasks/driver/qualify_transfer.py
root=.benchmark-runs/transfer-03
python3.13 "$driver" "$root" alchemy-native
python3.13 "$driver" "$root" cohesive-compact \
  --original .benchmark-runs/transfer-02 --feed "$COHESIVE_NUGET_LOCAL_FEED"
```

Inspect `qualification/<arm>` under the output root for the starter and
each task's checkpoint, grade and test output. Database hashes identify
the local archives for this replay. New dumps can differ between runs.
Coordinate the SDK pin with the discovery work before scheduling model trials.

## Matched author comparison

The [frozen plan](../../../../experiments/fulfillment-transfer-v3.json) uses
Codex only, without a discovery sidecar. The SDK discovery thread confirmed
the isolated #855 pin before launch. Raw Alchemy uses the original transfer-01
starter and seed. The other two arms use the qualified application trees
and starter archives above. Reference solutions are excluded from all three.

Each of three blocks runs one trajectory per stack. Seed 270 places each
stack in each position once. A failed partial release blocks all three
descendants. Failed cancellation blocks ranked picking only. Each attempted
task gets 45 minutes and 60,000 uncached input plus output tokens. Usage
includes any overshoot at the last event. Report gross tokens separately.

Use an isolated root with the original initial-alchemy directory, the
qualified initial-alchemy-native and dotnet/cohesive-compact directories,
and the two qualification/<arm>/starter.dump files. The driver verifies
source, archive, request, image and controller pins. Run one controller
per root. The first command consumes quota and skips resolved slots.

```sh
export PYTHONPATH="$PWD"
driver=benchmarks/order-fulfillment/tasks/driver
root="$PWD/.benchmark-runs/transfer-03"
python3.13 "$driver/transfer.py" "$root" "$root" "$exec_server" codex --matched
python3.13 "$driver/transfer_report.py" "$root" --matched
```

### Author results

[Validated summary and all 36 slots](author-results.json) · [Tracking issue](https://github.com/cohesivesystems/cohesive-evals/issues/270)

All nine trajectories reached every task. No setup failures or blocked slots.
Each row totals 12 independent author sessions across three trajectories.
Tests count passing participant commands, which can include inherited tests.

| Stack | Evaluator | Tests | Charged tokens | Gross tokens | Net production LOC | Net test LOC |
|---|---:|---:|---:|---:|---:|---:|
| Raw Alchemy | 12/12 | 12/12 | 292,279 | 2,792,236 | +620 | +1,425 |
| Native Alchemy | 10/12 | 11/12 | 415,734 | 5,965,397 | +603 | +1,538 |
| Compact Cohesive | 12/12 | 12/12 | 508,357 | 7,958,344 | +950 | +2,293 |

Gross includes cached input. Net LOC sums each task's change from its own
parent over all repetitions and branches. It measures editing volume imperfectly
and does not measure comprehension directly. Median production LOC at the
ranked endpoint was 480, 581 and 1,126 respectively. At the separate dispatch
endpoint it was 474, 564 and 1,059.

| Median charged tokens per task (n=3) | Raw Alchemy | Native Alchemy | Compact Cohesive |
|---|---:|---:|---:|
| Partial release | 21,520 | 45,520 | 52,403 |
| Cancel remainder | 25,801 | 36,295 | 59,980 |
| Ranked pick list | 28,203 | 28,276 | 30,589 |
| Dispatch view | 22,183 | 25,730 | 31,695 |

Partial release and cancellation account for 173,912 of the 216,078 extra
charged tokens for compact Cohesive versus raw Alchemy (80.5%). Cohesive
repeat 3 cancellation crossed the stop threshold at 60,026 tokens and the
saved submission passed both checks. The other 35 sessions completed normally.
Prioritize these two command changes for the next SDK investigation. The
stacks differ in starter size and persistence design, and three repetitions
cannot isolate a causal SDK effect.

### Failure diagnosis

Native dispatch repeats 2 and 3 returned zero instead of two after the
warehouse changed the hold flag and supplied a released allowance together.
Both inherited a partial-release trigger that reset the allowance on a hold
change. Their own test commands passed. In disposable copies we removed only
the allowance rewrite block from mark_warehouse_write, preserving the pending
revision. Both then passed the dispatch evaluator including 24 writer changes
and two resyncs. The third implementation preserved the supplied allowance.

Native ranked repeat 2 passed the evaluator. Its pick-list test exceeded its
20-second readiness deadline after migration and restart. Replaying the same
patch unchanged passed once. The cause of that timeout remains uncertain.
These three diagnostic replays used no model calls and leave all scores intact.

[Command token review](command-review.md) compares all 18 partial-release and cancellation submissions, with separate input, output, activity and LOC measurements.
