# Reassignment on Lean and Rust

[Task](../task.md) · [Entry](Reassignment.lean) · [SDK #1171](https://github.com/cohesivesystems/cohesive/pull/1171) · [Evidence](report.json)

The [declaration](https://github.com/cohesivesystems/cohesive/blob/af8da0f83e530e8f7b8b19254fb138d16d1076bb/lean/Examples/Reassignment.lean)
names the line key, the parent reference, the assignment key, three
review labels and the consumer routes. The author asserts that each line
contributes only through its assigned order. The host checks those bindings
and keeps two different kinds of state. Every committed reassignment gets
its own review identity. Repeated changes to a location can share one
page refresh. Other sources retain broad invalidation.

## Carry and upgrade

Run the [cutover qualification](../../search-cutover/lean-rust/SUBMISSION.md)
with `--carry`. After the original grader stops the app, the fixture saves
PostgreSQL and a native Elasticsearch snapshot before injecting the cutover
checkpoint failure. Each reassignment schedule restores the pair into fresh
containers. The candidate SDK reproduces the prior deployment byte for
byte. Before upgrading, the probe checks all three documents and versions,
cold HTTP reads, the active alias and a 404 from the missing review route.

Stop writers and hosts. Obtain the target pin by seeding an empty deployment
on a disposable database containing the original warehouse schema. Check
that the only addition is `reassignment`. Run the ranked offline pin migration
and [reassignment.sql](https://github.com/cohesivesystems/cohesive/blob/af8da0f83e530e8f7b8b19254fb138d16d1076bb/rust/src/host/postgres/reassignment.sql).
The probe runs both steps twice and checks the existing ledgers. The
[adapter notes](https://github.com/cohesivesystems/cohesive/blob/af8da0f83e530e8f7b8b19254fb138d16d1076bb/rust/PUBLICATION.md)
describe writer privileges, recovery and the serial-writer constraint.

## Observations

The unchanged [grader](../verify_moves.py) passed with the standalone
launcher and local container addresses. Move, reversal and repeat produced
IDs 2, 3 and 4. The rollback consumed a sequence value without producing
a review. Both active consumers met the two-second checks. The unrelated
document H stayed at version 3. The original inventory credit and all
1,024 imported tickets survived. An additional insert and delete produced
no review. A paused replay queued 69 occurrences and drained across the
64-row batch boundary. A delayed receipt commit was visible by the time
pause returned.

A second restore exercised the [deferred failure](../commit_fault.py)
against the SDK receipt table. The initial fixture used an unqualified
marker sequence and timed out under the host's restricted search path.
Qualifying it in public made the intended deferred exception observable.
Both pages converged during the failure. Exactly one pending delivery
survived, and restart and replay preserved one review with ID 1.

This is a maintainer qualification on loopback. It excludes scored agent
sessions and the C# bounded simulation. The original task, grader and
frozen results are unchanged.

## Reproduce

Use the [cutover prerequisites](../../search-cutover/lean-rust/SUBMISSION.md)
from the evals repository root with all three SDK commits in COHESIVE_REPO.

```sh
export PYTHONPATH="$PWD"
out=$(mktemp -d)
tasks=benchmarks/order-fulfillment/tasks
pages=$tasks/search-cutover/lean-rust
moves=$tasks/reassignment/lean-rust
python3.13 -B benchmarks/lean-rust/common.py history "$out/base" --prepare "$COHESIVE_REPO"
python3.13 -B "$pages/carry.py" "$out/base" "$out/history"
python3.13 -B "$pages/run.py" "$out/pages" "$out/history" "$out/carry" --carry --prepare "$COHESIVE_REPO"
python3.13 -B "$moves/qualify_moves.py" "$out/sdk" "$out/carry" "$out/result" --prepare "$COHESIVE_REPO"
python3.13 -B "$moves/test_evidence.py"
```

The last command checks the committed report offline. The live run writes
a new report to the output directory. Snapshot hashes vary per run.
