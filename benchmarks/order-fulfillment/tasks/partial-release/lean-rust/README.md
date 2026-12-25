# Partial release on the Lean/Rust checkpoint

This [development trajectory](evidence/trajectory.json) carries the
[shipping checkpoint](../../checkpoint/lean-rust/README.md) through the
[first product request](../task.md). The [v1 scorer](evidence/score.json)
credited four new and four inherited obligations. A maintainer supplied the
implementation and the migration. These observations establish a passing
reference for the tested configuration. They measure neither authoring time
nor a difference between agents or frameworks.

## Behavior

A packed order on hold has three remaining units. Granting two leaves the hold
in place. Shipping one leaves two remaining and one authorized. Shipping two
now returns 409 and leaves both balances unchanged. Unpacking and repacking
preserve the grant. A new hold or full release clears it.

[Allowance.lean](Allowance.lean) checks the requested grant against
`remaining - released` before addition. The [application patch](release.patch)
adds the field, revises the model and binds HTTP and offline commands.
The entity invariant bounds the allowance between zero and the remaining
quantity, requires an unheld order to have no allowance and equates zero
remaining with Shipped. Lean checks the exported transitions before Rust
runs them. Rejections retain the original state. The Lean API maps
invalid quantities to 400 and business conflicts to 409.

## Offline migration

[migrate.sql](migrate.sql) targets exactly the two PostgreSQL deployment
pins observed on empty stores built by this fixture. Drain the old dispatcher
and stop all writers first. Run the script with psql against that isolated
benchmark database, then start the new host using its own deployment file.

```sh
psql -X -v ON_ERROR_STOP=1 -f migrate.sql
```

Both hosts use storage format 3. The migration changes the application on
that format. Upgrading the earlier format 2 database is outside this check.
The script checks the deployment pin and every physical route on both the
initial migration and a retry. Orders route by scope, inventory by identity
and reservations by the ordered tuple `(line, scope, identity)`. The initial
migration also rejects pending journal entries and unexpected order shapes.
It initializes each allowance to zero, increments each order's storage
version once and changes the deployment pin in the same transaction.
It preserves the original fulfillment ledger, receipts and unrelated rows.
A second invocation on a correctly routed target returns without rewriting anything.
This is a fixed upgrade for one example with a single active dispatcher.
In-flight workflow history must finish on the old version. It does not
support rolling upgrades or arbitrary model changes.

## Evidence

| Check | Result |
|---|---|
| [Shared driver](../../driver/grade_release.py) | All 33 assertions passed on the carried order. The second migration ran after shipping one of two authorized units. |
| [Upgrade and restart](evidence/upgrade.json) | Both hosts rejected the opposite pin. Retrying the original completed request preserved its receipt and stock. A pending request blocked migration and completed on the old dispatcher. Foreign pins, drift in each of the three routes and mixed row shapes failed without changes. |
| [Bounded oracle](../../../../../cohesive_evals/oracles/release.py) | All 468 outgoing edges across 26 reachable three-unit states matched by HTTP status and persisted state. Each edge ran on a separate order reached through a clean prefix. |
| Inherited lifecycle | 130 offline paths, 450 command observations, 20 public route checks and a restart while unpacked with a grant. |
| [Inventory facts](evidence/invariants.json) | Three 60-command traces matched both existing v1 reference baselines. |
| [Durability regression](evidence/recovery.json) | 52 public observations matched, ten recovery cases passed, 1,000 identities retained across restart and six application defects detected. |

## Reproduction

Follow the [checkpoint prerequisites](../../checkpoint/lean-rust/README.md).
Use a local Cohesive checkout containing commit `9e391323bb6d3462145fe2eff553fdd58f137d74`.
From the evals root use fresh output directories and Python with assertions enabled.

```sh
export PYTHONPATH="$PWD"
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
case_dir=benchmarks/order-fulfillment
release=$case_dir/tasks/partial-release/lean-rust
old=$case_dir/artifacts/checkpoint-build
new=$case_dir/artifacts/release-build
out=$case_dir/artifacts/release-run
python3.13 -B "$case_dir/tasks/checkpoint/lean-rust/lifecycle.py" /path/to/cohesive "$old"
python3.13 -B "$release/release.py" /path/to/cohesive "$new"
python3.13 -B "$release/evaluate.py" "$old" "$new" "$out"
python3.13 -B -m cohesive_evals evolution-score --graph "$case_dir/sequences/graph-v1.json" \
  --input "$out/trajectory.json" --output "$out/rescored.json"
```

The upgrade and fresh HTTP runs both record the [release model](../../../../../cohesive_evals/oracles/release.py),
[transition protocol](../../../../../cohesive_evals/oracles/protocol.py) and
[shared driver](../../driver/grade_release.py) by their canonical repository
paths. The [evidence tests](../lean-http/test_evidence.py) compare those
hashes with the current checkout.

The evaluation uses the two actual hosts on the same disposable database
for the upgrade, then separate disposable stores for controls and regression.
It emits a passing reference trajectory only after both phases succeed and
their inputs agree. An error stops the run. It does not derive partial credit
from interrupted or failed reference runs. Full logs, seeds and traces stay
in the output directory. The checked-in evidence retains results and hashes.
