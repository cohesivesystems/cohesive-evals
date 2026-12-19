# Reassignment on Lean and Rust

[Task](../task.md) · [Entry](Reassignment.lean) · [SDK #1176](https://github.com/cohesivesystems/cohesive/pull/1176) · [Evidence](report.json)

The [declaration](https://github.com/cohesivesystems/cohesive/blob/ca2e33a09d105bff923220a7885b2f3cd5343ed9/lean/Examples/Reassignment.lean)
selects a committed change of order on a line, projects three fields
from the two row images, materializes by occurrence and binds the
collection through a named API. The application supplies no page
dependency hints. The SDK compiles page impact independently from the
original picking query.

[Streams.lean](Streams.lean) runs a second deployment with no search
resource. A single transaction moves a line and changes an assignment's
location. The line review is delivered while the location collection is
paused. A restart, resume and replay preserve the two distinct payloads
and identities. This checks that neither capture nor delivery needs a
publisher and that stores are matched by reference across declaration order.

### Transactional event publication

The same deployment also materializes `events Benchmark.StockReserved`
and `events Benchmark.StockDepleted from Benchmark.takeStock`. Both use
the same occurrence identity policy and asynchronous maintenance as
the two update projections. They require no application-owned Rust worker.

With two units in stock, a deferred trigger fails the first attempt to
reserve both units at commit. The HTTP response is 503. A fresh read sees
both units, and independent SQL finds no receipt, pending entry or retained
publication. After removing the fault, two separate one-unit commands
succeed. A third returns 409. Depletion is delivered while reservations
are paused. Restart preserves the pause. Resume and replay preserve two
distinct IDs for the equal reservation payloads and one depletion.

These are fresh HTTP commands. The SDK directly exercises retry with a
stable receipt identity and rollback of an enclosing workflow transaction.
This probe covers the local PostgreSQL outbox and delivered collection.
It makes no external broker delivery claim.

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
that only `changeStreams` and `pageImpact` are added. Check the exact
physical routes against the expected direct, through-parent and full
refresh strategies. Run the ranked offline pin migration, then apply
[changes.sql](https://github.com/cohesivesystems/cohesive/blob/ca2e33a09d105bff923220a7885b2f3cd5343ed9/rust/src/host/postgres/changes.sql)
and [impact.sql](https://github.com/cohesivesystems/cohesive/blob/ca2e33a09d105bff923220a7885b2f3cd5343ed9/rust/src/host/postgres/impact.sql).
The probe runs each step twice and checks the existing ledgers. The
[adapter notes](https://github.com/cohesivesystems/cohesive/blob/ca2e33a09d105bff923220a7885b2f3cd5343ed9/rust/PUBLICATION.md)
describe writer privileges, recovery and the serial-writer constraint.
This upgrade starts at cutover. Conversion of an existing experimental
review ledger from SDK #1171 is outside this test.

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

After those checks, a stock change at B advanced only its version from
8 to 9. A and H stayed at 8 and 3. With search paused, an assignment
update followed by a stock edit retained the broader pending work. All
three documents advanced to version 10 on resume. The exact version numbers
may vary. The independent test checks which documents changed.

A second restore exercised the [deferred failure](../commit_fault.py)
against the SDK receipt table. An earlier fixture used an unqualified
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
