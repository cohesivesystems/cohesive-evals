# A1 · Committed order history

[Request](task.md) · [Checks](checks.py) · [Recorded run](results.json) · [Issue #401](https://github.com/cohesivesystems/cohesive-evals/issues/401)

This development qualification starts from the [repaired cancellation application](../remainder/README.md). The reference uses its conventional .NET host and PostgreSQL. It tests the grader before any matched author sessions. The v1 graph and scores stay frozen. A2 adds actor and source attribution later.

## What Cohesive already supports

Source audit at `d3e74a51`. The archived [Cohesive repair](../remainder/repairs/cohesive.patch) predates this revision. No SDK or participant pins changed.

| Capability | Implication for A1 |
|---|---|
| [Transition evidence](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/Cohesive.Transitions/Execution/TransitionDecision.cs#L345-L440) records actual writes, their values and changed paths. [Decisions](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/Cohesive.Transitions/Execution/TransitionDecision.cs#L474-L528) also carry machine movements. | A proposed edit can be inspected offline. Multiple writes can cancel each other out. Compare the initial and final visible values and wait for the surrounding transaction to succeed. |
| [Entity history](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/Cohesive.Storage/EntityReconstitution.cs#L5-L32) retains complete replacement actions. [Marten](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/adapters/Cohesive.Adapters.Marten/README.md#one-commit-boundary) can enlist the append in a repository transaction, with either row or stream authority. | State authority suffices for an audit use case. Replaying a stream can rebuild state, but its actions can include unchanged decisions. The public timeline needs an opening boundary, explicit field selection and summaries. |
| [Prepared PostgreSQL transitions](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/adapters/Cohesive.Adapters.Postgres/PostgresLocalTransaction.cs#L61-L80) reject a history attachment. [Atomic Process binding](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs#L219-L228) calls the same preparation method. | The cancellation repair applies order and stock transitions under one local transaction. Adding a history binding to that registration fails at setup. Logging on a successful inner transition would be premature if the later credit or commit fails. |

A useful SDK follow-up would let one entity policy select public fields, attach labels and capture the net change for both repository and local transaction writes. Persist the selected facts in the same transaction and render the summary from those facts. Treat opening snapshots for existing orders as an explicit migration. Keep application-specific storage controls out of the participant request.

## Qualification

The runner verifies the repaired **source** against the [next stage's seal](../ranked/evidence/conventional/checkpoint.json) and restores the earlier [pre-cancellation database](../remainder/evidence/conventional/checkpoint.json) by digest. The next stage’s database has already cancelled the order. The parent runs its own upgrade before the [second order and synthetic private markers](fixture.sql) are added. Both orders have a three-unit reservation and seven units available on separate SKUs.

| Order | Opening | Later checks |
|---|---|---|
| `legacy` | One shipped, two remaining, one released | Defer a [failure](rollback.sql) to commit after both writes. A sequence witnesses the fault across rollback. Verify no new entry or credit, restart, retry and repeat after migration. |
| `sample` | Three remaining, none released | Reject shipment, repeat the existing hold, grant two, ship one and cancel two. After shipment both orders have identical state but distinct histories. |
| New order | Created through HTTP after rollout | Empty history with the initial draft snapshot, retained across restart and migration. |

The grader uses fixed expected balances and literal summaries. At each checkpoint it compares the full history, shipping state, reservation balance and available stock. Two successful cancellations leave nine units available on each SKU. The [reference trigger](reference/migrate.sql) records allowlisted snapshots in the same transaction as each order update. The [endpoint](reference/Audit.cs) compares consecutive snapshots. This works for the inherited one-order-write commands. A future command with several writes to the same order could require coalescing.

The runner compiles four separate defective servers. Each must fail its designated assertion. A build error, a missing fault witness or a fixture failure cannot count as detection.

| Defect | Required assertion |
|---|---|
| Swap before and after in the structured field | `grant/fields` |
| Repeat an entry | `grant/count` |
| Describe the new value twice | `grant/summary` |
| Expose a private note | `opening/envelope` |

## Reproduce

Run from the repository root with Python 3.11, the pinned .NET SDK, cached NuGet packages and the existing Docker fixtures. Use a fresh temporary directory outside the checkout.

```sh
export PYTHONPATH="$PWD"
tasks=benchmarks/order-fulfillment/tasks
scratch=$(mktemp -d)
python3.11 "$tasks/build.py" "$scratch/pair"
python3.11 "$tasks/audit-history/qualify.py" "$scratch/pair" "$scratch/run"
```

Inspect `$scratch/run/results.json`. Each variant starts from the same private copy of the opening archive. A fresh PostgreSQL dump can have a different binary hash across runs. Compare the sealed parent inputs, independent observations and control names.

The reference passed 15 history checkpoints. All four controls failed at the expected assertions. The inherited [cancellation grader](../remainder/grade.py) also passed 310 observations across both serial orders and three races. That suite checks retained behavior. The separate history checks above exercise serial edits and rollback.

To repeat the retained suite on the same opening fixture, supply its digest in the format the existing grader reads.

```sh
run="$scratch/run"
mkdir "$run/retained"
ln -s ../opening.dump "$run/retained/database.dump"
python3.11 - "$run" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
digest = json.loads((root / "results.json").read_text())["openingDatabaseSha256"]
(root / "retained/checkpoint.json").write_text(json.dumps({"databaseSha256": digest}))
PY
python3.11 "$tasks/remainder/grade.py" "$run/reference" "$run/retained" "$run/retained.json" --sql "$tasks/audit-history/reference/migrate.sql"
```
