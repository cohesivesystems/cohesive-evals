# PostgreSQL and Cosmos DB fulfillment

[Qualification #337](https://github.com/cohesivesystems/cohesive-evals/issues/337)
runs the public G0 suite and inventory model against the
[Lean/Rust SDK](https://github.com/cohesivesystems/cohesive/commit/9e391323bb6d3462145fe2eff553fdd58f137d74)
used by the [PostgreSQL reference](../lean-rust/README.md).
The three mixed deployments share the application program exported by
[BenchmarkDeployment.lean](https://github.com/cohesivesystems/cohesive/blob/9e391323bb6d3462145fe2eff553fdd58f137d74/lean/Examples/BenchmarkDeployment.lean).
Each runs the unmodified Rust fulfillment host against PostgreSQL 17 and
the local Azure Cosmos DB Linux preview emulator. No Aspire host runs here.

**Use these results for G0 correctness only.** The mixed profiles explicitly
accept host-local queue loss. They cannot enter a benchmark requiring durable
workflow acceptance. The [interruption observation](evidence/interruption.json)
records a counterexample.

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
  must equal the [checkpoint facts](../../full-stack/checkpoint/lean-rust/evidence/invariants.json).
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
with `qualifiedForDurableExecution: false`. A future recovery construction
must qualify the full durability protocol under
[cohesive#1012](https://github.com/cohesivesystems/cohesive/issues/1012).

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

## Reproduce

Use Python 3.13 with assertions enabled, Git, Docker, curl, the pinned Lean
toolchain via Lake, Rust with Cargo and Z3. From the evals repository root,
use fresh output directories and a Cohesive checkout containing
`9e391323bb6d3462145fe2eff553fdd58f137d74`.

```sh
set -e
export PYTHONPATH="$PWD" CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
docker pull postgres:17.10-alpine3.24
docker pull mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator:vnext-EN20260810
case_dir=cross-layer/order-fulfillment
mixed=$case_dir/durability/lean-mixed
out=$case_dir/artifacts/mixed
python3.13 -B "$mixed/mixed_build.py" /path/to/cohesive "$out/build"
for profile in Mixed BySku ByScopeSku
do
  python3.13 -B "$mixed/grade.py" "$out/build" "$out/$profile" "$profile"
done
python3.13 -B "$mixed/interruption.py" "$out/build" "$out/loss"
python3.13 -B "$mixed/test_mixed.py"
```

The final command checks the committed evidence and observer controls.
To refresh the reports after all commands succeed, copy each profile's
`report.json` to `evidence/<profile>.json` and `loss/observed.json` to
`evidence/interruption.json`, then rerun the tests. Keep executable files,
emulator helpers, logs, seeds and per-command traces under ignored artifacts.
The source archive includes the SDK's emulator harness in addition to Lean
and Rust, so its digest differs from the PostgreSQL-only archive.
