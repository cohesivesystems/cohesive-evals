# PostgreSQL and Cosmos DB fulfillment

[Qualification #337](https://github.com/cohesivesystems/cohesive-evals/issues/337)
runs the public G0 suite and inventory model against the
[Lean/Rust SDK](https://github.com/cohesivesystems/cohesive/commit/9e391323bb6d3462145fe2eff553fdd58f137d74)
used by the [PostgreSQL reference](../lean-rust/README.md).
The three mixed deployments share the application program exported by
[BenchmarkDeployment.lean](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/lean/Examples/BenchmarkDeployment.lean).
Each runs the unmodified Rust fulfillment host against PostgreSQL 17 and
the local Azure Cosmos DB Linux preview emulator. No Aspire host runs here.

**The original three profiles cover G0 correctness only.** They explicitly
accept host-local queue loss. They cannot enter a benchmark requiring durable
workflow acceptance. The [interruption observation](evidence/interruption.json)
records a counterexample. The [durable fixed-scope qualification](#durable-fixed-scope-recovery)
uses a separate deployment and a newer runtime.

## What was checked

| Deployment | PostgreSQL routes for order and reservation | Cosmos inventory route | Public checks | Inventory commands |
| --- | --- | --- | ---: | ---: |
| [Mixed](evidence/Mixed.json) | scope for both | scope | 52 | 180 |
| [BySku](evidence/BySku.json) | ID and (scope, ID) | SKU | 52 | 180 |
| [ByScopeSku](evidence/ByScopeSku.json) | ID and (scope, ID) | (scope, SKU) | 52 | 180 |

The scope is `local`. Identity-based deployments use an immutable directory
of seed keys. Ordered tuples are JSON array strings in the emulator's
`/partitionKey` field. The public seed has 11 SKUs. The independent inventory
workload starts on fresh stores with nine SKUs. Each keyed read of a complete
inventory collection checks the items twice to detect a changed version.

- The [public contract](../../conditions/conventional/tests/contract_tests.py)
  compares the full normalized trace with both paired reference hosts and the
  PostgreSQL-only Lean/Rust digest. It includes order details, availability,
  exact read limits, submitted orders, compensation and concurrent duplicate admission.
- The [independent model](../../verification/invariants.py) checks the three
  60-command sequences after each settled operation. The observer reads stock
  directly from Cosmos and reservations through a read-only SQL transaction.
  It checks that PostgreSQL holds neither stock nor stock receipts. Final facts
  must equal the [checkpoint facts](../../tasks/checkpoint/lean-rust/evidence/invariants.json).
- Five inventory decisions are retained in the public run. The submitted SKU
  has a rejected reserve at five units, an applied reserve leaving three and a
  release restoring five. The successful SKU has one debit despite retries.
- A stale conditional replacement must return 412 and leave the item untouched.
  The [SDK replay test](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/rust/src/host/postgres/tests.rs)
  loses the provider response after a successful write, reconnects and reuses
  the same direct occurrence. It checks the returned state, event, changed
  intent and wrong authority. The physical version advances exactly once.
  Both keyed deployments also refuse missing, misrouted and changing partitions.
- The build checks the [Lean realization proof](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/lean/Examples/Proofs/Realization.lean),
  the [storage checks](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/lean/Examples/Proofs/Storage.lean)
  and [two rejected recovery configurations](Boundary.lean). The runner compares
  the runtime's inspected witnesses with the deployment and records the
  provider assumptions. A proof under those assumptions cannot verify Azure.

## Recovery limit

[interruption.py](interruption.py) uses the same [after-reserve oracle](../verify.py)
as durable qualification. With the fixed-scope deployment it waits for HTTP 202
and the real Cosmos conditional write. It withholds the response, kills only the
Rust process and starts a new host on the same two stores. No second POST occurs.

The original result URL returned 404. The inventory item retained the debit
from five to two and one reserve receipt. The SQL order remained Draft with
zero reservations. The observer accepts only this specific missing-result
failure and verifies the state independently. A setup failure, wrong error or
unexpected recovery stops the run. The control produces a separate observation
with `qualifiedForDurableExecution: false`. The opt-in recovery construction below addresses
[cohesive#1012](https://github.com/cohesivesystems/cohesive/issues/1012).

## Durable fixed-scope recovery

[Qualification #343](https://github.com/cohesivesystems/cohesive-evals/issues/343)
pins [SDK 19a92b20](https://github.com/cohesivesystems/cohesive/commit/19a92b20dbfd63fbf91b9f2e7085fb84f45ce830).
[DurableMixed](https://github.com/cohesivesystems/cohesive/blob/19a92b20dbfd63fbf91b9f2e7085fb84f45ce830/lean/Examples/DurableMixed.lean)
requires durable acceptance and selects `.postgresWithReceipts database`.
Compare its [mixed recovery report](evidence/recovery.json) with the
[PostgreSQL control](evidence/postgres.json) from the same build. The earlier
host-local deployments and their evidence retain their original pin.

| After Cosmos commits the debit and the host dies before seeing its reply | Mixed | DurableMixed |
| --- | --- | --- |
| Initial acknowledgment | 202 | 202 |
| Original result URL on restart, without resubmission | 404 | 200 ReservedAndSubmitted |
| Reserve receipts for request A | 1 | 1 |
| Stock after A | 2 | 2 |
| Recorded reservations for A | 0 | 1 |

The [driver](recovery.py) runs the unchanged [recovery oracle](../verify.py)
for all ten schedules. For reserve and compensating release it holds the
successful conditional replacement reply in the gateway until the production
process has died. Other crash barriers use the existing PostgreSQL probe.
The observer reads the invocation, command intents and local receipts in one
PostgreSQL statement. While dispatch is parked or settled it joins Cosmos
receipts by instance and step. Each command must match one physical owner's
receipt, including the root, key, operation and payload. The compensation
case restores stock to five and records no reservation. Successful cases
later include follow-up orders B and C in the final physical totals.

The oracle checks recovery by GET before any duplicate submission for an
acknowledged request. An uncertain admission can be retried. Further
checks cover conflicting input, a second restart, the 1,000-identity
capacity boundary, a foreign inventory installation and unlogged command
intents. Both deployments run the 52 public checks and three 60-command
inventory workloads. The six existing mutation tests target PostgreSQL.
The split run repeats the host-local 404 as a separate negative control.

This qualifies **one active dispatcher and process replacement** on the
fixed scope. Both stores remain available and retain committed data.
The [SDK protocol](https://github.com/cohesivesystems/cohesive/blob/19a92b20dbfd63fbf91b9f2e7085fb84f45ce830/rust/RECOVERY.md#recovery-across-independent-authorities)
requires current reads, conditional writes, stable placement and retained
receipts. Independent restores, overlapping workers, live Azure durability,
unbounded retention, SKU and composite recovery, and performance remain
outside this result. No participant scores change.

### Reproduce the durable run

Use the same tools and Docker images listed below, a checkout containing
`19a92b20dbfd63fbf91b9f2e7085fb84f45ce830` and fresh output directories.
The builder exports Lean, Rust and the emulator harness in one Git archive.
The runner selects each compiled model directly from the resulting build.

```sh
set -e
export PYTHONPATH="$PWD" CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
case_dir=benchmarks/order-fulfillment
mixed=$case_dir/durability/lean-mixed
out=$case_dir/artifacts/durable-mixed
python3.13 -B "$mixed/recovery_build.py" /path/to/cohesive "$out/build"
python3.13 -B "$mixed/recovery.py" postgres "$out/build" "$out/pg"
python3.13 -B "$mixed/recovery.py" mixed "$out/build" "$out/mixed"
```

After reviewing both successful runs, refresh `evidence/postgres.json`
and `evidence/recovery.json` with the respective `report.json` files.
Run `python3.13 -B "$mixed/test_recovery.py"` to compare the retained
reports with one another and the current verifier inputs.

## Reconciliation with Aspire First

The C# [storage model](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/eng/examples/aspire-first/PostgresCosmosWorker/PostgresCosmosStorage.cs),
[resource composition](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/eng/examples/aspire-first/PostgresCosmosAppHost/PostgresCosmosFulfillmentInfrastructure.cs)
and [integration tests](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/src/Cohesive.Adapters.Aspire.Tests/PostgresCosmosIntegrationTests.cs)
place orders and reservations in PostgreSQL, use a fixed inventory partition
and resolve the same workflow against that placement. The
[composition tests](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/src/Cohesive.Adapters.Aspire.Tests/PostgresCosmosCompositionTests.cs)
reject a shared snapshot claim. The mixed Lean deployments likewise require
explicit independent reads for the two joined views. No cross-store atomic
commit, simultaneous snapshot or concurrent inventory workload is claimed.

C# uses a native transactional batch for stock and its receipt. Rust replaces
one bounded item containing rows and receipts per physical partition using an
ETag. The [SDK gateway](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/rust/examples/realization.py)
transports requests to the emulator. Retention, item size, seed membership and
current reads remain explicit constraints. The loopback HTTP client and
emulator are unsuitable for latency or production capacity comparisons.
The SKU and composite deployments extend beyond the fixed C# example.

## Reproduce the original host-local runs

Use Python 3.13 with assertions enabled, Git, Docker, curl, the pinned Lean
toolchain via Lake, Rust with Cargo and Z3. From the evals repository root,
use fresh output directories and a Cohesive checkout containing
`9e391323bb6d3462145fe2eff553fdd58f137d74`.

```sh
set -e
export PYTHONPATH="$PWD" CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
docker pull postgres:17.10-alpine3.24
docker pull mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator:vnext-EN20260810
case_dir=benchmarks/order-fulfillment
mixed=$case_dir/durability/lean-mixed
out=$case_dir/artifacts/mixed
python3.13 -B "$mixed/mixed_build.py" /path/to/cohesive "$out/build"
for profile in Mixed BySku ByScopeSku
do
  python3.13 -B "$mixed/grade.py" "$out/build" "$out/$profile" "$profile"
done
python3.13 -B "$mixed/interruption.py" "$out/build" "$out/loss"
```

To refresh the reports after all commands succeed, copy each profile's
`report.json` to `evidence/<profile>.json` and `loss/observed.json` to
`evidence/interruption.json`. Run `python3.13 -B "$mixed/test_mixed.py"`
to verify the recorded hashes and observer controls. Keep executable files,
emulator helpers, logs, seeds and per-command traces under ignored artifacts.
The source archive includes the SDK's emulator harness in addition to Lean
and Rust, so its digest differs from the PostgreSQL-only archive.

Both suites compare recorded inputs directly with the current files. Refresh
the [PostgreSQL reference and checkpoint](../lean-rust/README.md#refresh-the-complete-reference)
first if their inputs changed. The [original mixed-store evidence](https://github.com/cohesivesystems/cohesive-evals/tree/43347ba5260079277b1e1dd6bc9815087aa65a87/cross-layer/order-fulfillment/durability/lean-mixed)
is available with the [original verifiers](../lean-rust/README.md#verifier-provenance).
