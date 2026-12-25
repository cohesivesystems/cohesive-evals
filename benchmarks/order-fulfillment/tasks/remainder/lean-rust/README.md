# Cancel remainder on PostgreSQL with Lean and Rust

[Task](../task.md) · [Issue #356](https://github.com/cohesivesystems/cohesive-evals/issues/356) · [Report](evidence/report.json) · [Pre-upgrade database](evidence/database.dump)

The generic Rust host passed the shared cancellation grader. No application-specific
Rust was added. This is a maintainer qualification of one PostgreSQL authority.
There was no timed authoring session, token measurement or change to the historical
scores. The matched PostgreSQL and Cosmos recovery experiment is separate.

## Observations

| Gate | Observed |
| --- | --- |
| [Partial release](../../driver/grade_release.py) | 33 checks before upgrade and the same 33 after, plus draft submit and cancel on both |
| [Cancellation](../grade.py) | 310 named observations across both serial orders, three races and eight retries per schedule after restart |
| [Eligibility](../eligibility.py) | 18 checks for missing orders, zero or multiple reservations, unpacking, completed shipment and stock |
| [Inherited release workload](../offline_release.py) | All 3,452 command results and persisted states across 468 bounded paths and 64 seeded 32-command traces via HTTP |
| Failure and retry | Both the second write and deferred commit returned 503. Restart recovered the initial ledger. Retry credited stock once and a duplicate left physical state unchanged. |
| Negative controls | The parent failed at `entry/balance` with 404. An unknown deployment, an unsupported order state and pending work each blocked migration without changing stored data. |

Both serial outcomes conserve the original reservation of three units.
Cancelling first leaves one shipped, two cancelled and nine available.
Shipping first leaves two shipped, one cancelled and eight available.
Shipment won all three simultaneous races in the retained run. The grader
accepts either legal winner and checks both replies against the ledger.
The tests establish the observed histories, with no claim about the
frequency of either ordering under production contention.

## Application and checkpoint

[Shipping.lean](Shipping.lean) carries forward the
[earlier shipping declarations](https://github.com/cohesivesystems/cohesive-evals/tree/b08bef32/cross-layer/order-fulfillment/full-stack/partial-release/lean-rust)
on the current SDK. It uses the partial-release shipment guard and error
contract, including 400 for a nonpositive quantity. The ordinary draft
cancellation has the internal ID `orders/cancel-draft` so it can coexist
with the workflow `orders/cancel`. Their public routes remain distinct.
The details view projects the original reservation and current inventory.

The builder compiles that same file against two bindings.

- [Parent.lean](Parent.lean) supplies the revision 6 order without a cancellation counter.
- [Candidate.lean](Candidate.lean) imports the revision 7 schema, order invariant,
  cancellation transition, atomic workflow, balance query and lookup from
  [Examples.Remainder](https://github.com/cohesivesystems/cohesive/blob/1a761913727ccd3c6ded9ebbb94cd76cc77f98d6/lean/Examples/Remainder.lean).
  It exposes the new POST and GET alongside the previous routes.

The runner rebuilds the earlier checkpoint on the pinned SDK. It seeds a
held, packed three-unit order, grants two units and ships one through the
parent API. A cold host must read two remaining, one released, the original
reservation and seven available. The runner archives the stopped parent
and restores the same dump separately for each schedule and failure probe.
The comparison with the C# checkpoint covers the public shipping and
details payloads. Each implementation owns its own physical schema.
Eligibility uses a separate parent with the same four control orders as
the original grader because the generic seed operation initializes fresh storage.

The stock triggers check that the order update is already visible in the
same transaction. A PostgreSQL sequence outside transactional rollback
witnesses each injected fault. The grader compares entity bodies, versions,
receipts, invocations and deployment before and after the failure. A retry
increments the order and inventory versions once each. The duplicate must
leave the full snapshot unchanged. An early probe failed to resolve an
unqualified witness under the host's restricted search path. The grader
rejected that 503 and now uses the qualified sequence.

## Reproduce from the evals root

Use Python 3.13, Docker, the Lean toolchain pinned in the SDK, Rust with
Cargo and a local Cohesive repository containing `1a761913727ccd3c6ded9ebbb94cd76cc77f98d6`.
Use trusted sources and fresh output directories. The builder reads a
Git archive and hashes the binary and deployments. The runner starts
only local loopback services and removes its disposable PostgreSQL container.

```sh
export PYTHONPATH="$PWD" CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
case_dir=benchmarks/order-fulfillment
pilot=$case_dir/tasks/remainder/lean-rust
out=$case_dir/artifacts/lean-remainder
docker pull postgres:17.10-alpine3.24
python3.13 -B "$pilot/prepare.py" /path/to/cohesive "$out/build"
python3.13 -B "$pilot/qualify.py" "$out/build" "$out/run"
python3.13 -B "$pilot/test_evidence.py"
```

The last command checks the committed evidence offline against the
independent ledger, workload and historical check lists. To refresh the
evidence after a complete successful run, copy `report.json` and
`database.dump` together from the run into `evidence/` and run it again.
Build and infrastructure failures earn no behavioral credit.

## Upgrade an existing pilot database

Stop the parent and all writers. Use the exact parent and candidate builds
above. Back up the database, then apply [upgrade.sql](upgrade.sql) with
`psql -X -v ON_ERROR_STOP=1 -d "$DATABASE_URL" -f "$pilot/upgrade.sql"`
before starting the candidate. It checks the installed pin, locks the
tables and adds zero cancelled units to each prior order in the same
transaction as the new pin. Resolve pending work or a `Cancelling` order
on the old system first. Revision 7 has no such state. Repeating the
script on the target preserves the counter and row versions, including
after an actual cancellation. This migration is specific to the two
qualified pins.
