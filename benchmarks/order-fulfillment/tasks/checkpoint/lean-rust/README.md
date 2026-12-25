# Lean/Rust shipping checkpoint

The standalone reference passed the four [v1 baseline obligations](../../../graph-v1.json).
The [baseline row](evidence/baseline.json) records a development run. It earns
no authoring score on its own. The scorer requires a subsequent task. This
fixture starts with a new schema and fresh databases. It does not migrate
earlier G0 databases or implement partial release.

## What ran

| Gate | Local observation |
|---|---|
| [Lifecycle sequences](evidence/shipping.json) | 130 paths, 450 steps, zero differences against the independent step function |
| Public commands | 16 state/command pairs plus four missing-order responses matched the existing route table |
| Persisted state | Pack three units, hold, reject shipment, kill the process, recover the held order, release, ship one and then two |
| [Inventory and identity](evidence/invariants.json) | Three 60-command traces, with settled facts equal to both paired v1 baselines |
| [Durability regression](evidence/recovery.json) | 52 public observations, ten recovery cases, 1,000 distinct admissions including restart checks, six detected defects |

The public route checks and restart sequence use the same
[assertions](../lifecycle_checks.py) as the .NET pair. The offline run uses
[the existing oracle](../../../lifecycle-sequences/grade.py) in a separate
Python process because the .NET fixture and standalone build scripts both
load modules called `prepare` and `pilot`. The [driver](traces.py) translates
verbs and arguments, supplies the initial order and submits each trace to the
independent oracle. The grader compares rejected states too.

## Application boundary

[The source patch](baseline.patch) extends the pinned example's order
schema with a hold and remaining units, revisions its contracts, and binds
the named methods. It changes only application examples in a temporary
archive. [Shipping.lean](Shipping.lean) specifies the guards and writes.
Packing and unpacking preserve a hold. A hold blocks shipping. Shipping
the last unit makes the order Shipped, and the entity invariant requires
zero remaining units exactly in that state.

Both artifacts use the same Lean order module. [Offline.lean](Offline.lean)
selects that module alone for [MemoryCommands](sequences.rs), which supports
host-lifetime receipts. The HTTP service uses the durable PostgreSQL deployment
from [the prior qualification](../../../durability/lean-rust/README.md). The
[shipping API](Http.lean) binds seven routes to Lean commands and reads.
The generic Rust host returns the committed decision snapshot. Only
fixture import and the offline sequence driver need Rust example changes.
The offline projection makes no durability claim. The scheduler, database
availability and single-host assumptions from G0 still apply.

## Reproduce

Use the [pinned runtime revision](evidence/build.json), Git, Lean via Lake,
Z3, Rust with Cargo, Python 3.13 and the local Docker image
`postgres:17.10-alpine3.24`. Run from the evals repository root with fresh
output directories. Keep Python assertions enabled.

```sh
export PYTHONPATH="$PWD"
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
case_dir=cross-layer/order-fulfillment
checkpoint=$case_dir/full-stack/checkpoint/lean-rust
python3.13 -B "$checkpoint/lifecycle.py" /path/to/cohesive "$case_dir/artifacts/checkpoint-build"
python3.13 -B "$checkpoint/check.py" "$case_dir/artifacts/checkpoint-build" "$case_dir/artifacts/checkpoint-run"
```

The build records the source and executable hashes before grading.
The runner rechecks the build, runs both projections and the complete G0
durability qualification, then compares persisted facts and writes the
baseline. The summary files retain the observations and hashes. Host logs,
seeds, raw step traces and crash evidence remain under the local output
directories. Rebuild after changing either the application or the shared
build script. The [paired reference instructions](../../run-contract-v1.md)
require the .NET toolchain separately.

During development the paired conventional host returned 404 for hold when
its build directory was under the evals checkout. Git had skipped its
repository-relative patch. The [builder](../../build.py) now stops repository
discovery at the fixture's parent. Both paired hosts passed on rerun.
