# Order fulfillment benchmark

The [matched transfer study](campaigns/transfer-01/README.md) compares six stacks across four fulfillment changes using the same SDK inputs as the discovery screen.

The [Alchemy compatibility audit](campaigns/alchemy-qualification-338/README.md) covers both TypeScript starters through ranked picking, the dispatch branch and the restore of the historical import fixture. The [warehouse qualification](campaigns/alchemy-warehouse-340/README.md) continues both arms through live import and Elasticsearch cutover.

How well can a coding agent extend an existing fulfillment system while preserving what already works? Each task introduces a product request. The author inherits the application, data and commitments from the previous step on that path.

| Start here | Question |
|---|---|
| [Cohesive warehouse reference](tasks/native-warehouse/README.md) | How do atomic imports and hosted search publication behave under failure? |
| [Domain guide](domain/DOMAIN.md) | What happens to a held order when a customer receives only part of it? |
| [Task graph](sequences/TASK-GRAPH.md) | Which request comes next, and where does the application branch? |
| [Obligation graph](sequences/OBLIGATION-GRAPH.md) | Which behaviors can the evaluator verify independently? |
| [SDK discovery](../sdk-discovery/README.md) | Can an author find and use a native SDK capability for one fulfillment requirement? |
| [Full starter qualification](campaigns/transfer-03/README.md) | Can native Alchemy and compact Cohesive carry the four existing fulfillment changes? |
| [Alchemy shipment probe](probes/alchemy-native/README.md) | Can raw PostgreSQL and native Alchemy preserve receipts and rebuild shipping history across a restart? |
| [Oracle protocol](domain/oracle-v1.md) | How do graders request expected transitions, pages, decisions and reports from Python or another executable? |
| [Scoring guide](scoring/README.md) | How do observed results become scores for new and preserved behavior? |
| [Inventory concurrency](runtime-performance/concurrency/README.md) | How do optimistic and serialized commands behave when reservations compete for stock on PostgreSQL? |

The [development pilot](tasks/README.md) contains the current task packets, graders and session evidence. The [evaluation glossary](../../GLOSSARY.md) explains the experimental terms. Keep these guides and future requests outside participant workspaces.

## Development campaigns

The [TypeScript shipping replay](campaigns/typescript-preview-01) exercises conventional TypeScript, Effect and Alchemy. All three applications run the shared submission, inventory and lifecycle checks. The [multi-model plan](campaigns/multi-model-preview-01) separates the author, condition and available tools. The matched G0 fixtures below remain the two .NET applications.

The [native order placement benchmark](probes/order-placement/README.md) compares Cohesive and hand-written Npgsql from the initial stock read through the committed order read, including retry costs under contention.

## Baseline fixtures

These are the matched G0 starting applications for the [pilot protocol](protocol.md).
Each condition is a standalone .NET 10 service with PostgreSQL persistence,
order submission, stock reservation and compensation, and nested order reads.
The conventional condition uses domain methods and explicit Npgsql persistence.
The Cohesive condition uses entity transitions, a process definition, query models,
and the native PostgreSQL and ASP.NET adapters.

The visible Python tests use the shared HTTP client. When copying a condition out of the repo, dereference test symlinks (the fixture builders use `shutil.copytree` with its default settings).

The [persisted availability pilot](materialized-availability/README.md) adds and qualifies a materialized read model on isolated copies of these fixtures.

The [async availability evolution](async-availability/README.md) exercises worker lag, crash replay and writes during resync.

The [offline lifecycle sequence pilot](lifecycle-sequences/README.md) compares multi-command test suites on matched order defects.

The independent [Lean service probe](probes/lean-service/README.md) runs the same G0 HTTP checks
and persisted inventory sequences against PostgreSQL outside the scored pair.

The [HTTP dispatch study](probes/order-details-http/dispatch/README.md) tests Kestrel scheduling and server GC at 32 clients.
The [Linux comparison](probes/order-details-http/linux/README.md) measures how routing through a published PostgreSQL port affects throughput and tail latency.
The [32-client burst study](probes/order-details-http/burst/README.md) correlates long waits with independent
PostgreSQL probes and tests bounded waiting. The [native Order Details benchmarks](probes/order-details-http/io/README.md) compare
prepared reads in conventional C# and Cohesive on PostgreSQL 17.10. They measure PostgreSQL execution, socket reads and
worker scheduling at 32 clients and compare connection reuse at 1, 8, 32 and 64 clients. The [Npgsql comparison](probes/order-details-http/npgsql/README.md)
measures query shape and connection lifetime. Separate [stage profiles](probes/order-details-http/parameters/README.md#stage-profiles)
measure binding, row decoding, ordering and JSON construction for eight children.
The [column equality experiment](probes/order-details-http/column/README.md#column-equality)
shows how the order lookup can use both columns of the existing primary key without changing the schema.

## Run and verify

Each condition contains its own setup README, public contract, schemas, package
lockfile and identical visible HTTP checks. From this directory:

```sh
(cd conditions/conventional && dotnet restore --locked-mode && dotnet build --no-restore)
(cd conditions/cohesive && dotnet restore --locked-mode && dotnet build --no-restore)
python3 verification/verify.py
```

Verification requires Docker with `postgres:17.10-alpine3.24` available locally.
It creates a disposable container and separate databases, seeds both fixtures,
compares normalized HTTP observations, and removes the container afterward.
Logs and reports are written under ignored `artifacts/verification/`.
Give a participant only the selected condition directory. Parent protocol,
packaging and verification files are maintainer material.

## Dependency provenance

Cohesive packages were built from source revision
`b0af008d85871ad8866d7d4311707ecd926529de`, using SDK 10.0.402, at version
`0.1.0-eval.b0af008`. The 21 vendored packages include the dependency closure and
analyzers; the adjacent manifest records SHA-256 hashes. The packager exports
that Git revision, excluding working-tree changes. To rebuild from an authorized
local Cohesive source checkout:

```sh
python3.13 packaging/build-packages.py /absolute/path/to/cohesive
```

Rebuilding may change archive hashes; review and update the manifest together
with the packages. Source access and redistribution follow the upstream project
terms. These packages are fixture dependencies, not a public package release.

## Verification status

On 2026-11-03 both builds completed with zero warnings and errors. Both services
passed all 52 visible HTTP checks with identical normalized observations against
PostgreSQL 17.10. Checks cover domain outcomes, precedence, compensation, reads,
request replay, identity conflicts, invalid inputs and unrelated-state preservation.
Regression checks also cover Unicode ordinal sorting and exact row/serialized-byte
limits on both read endpoints (1,000 rows and 1,000,000 bytes; excess returns 422).
The verifier also runs [maintainer invariant sequences](verification/README.md)
against an independent settled-state model and read-only persistence observer.
This establishes tested G0 parity, not independent design review or full oracle qualification.

Evolved checkpoints G1–G3 have since been implemented and qualified (see below).
Independent conventional review, H/L references and oracle qualification,
acceptance-breadth review, campaign admission, calibration and scored agent runs
remain pending. Hold and review-marker target implementations are deliberately
absent from participant starting applications.

## Qualification and durability follow-through

[Application-defect qualification](qualification/README.md) builds isolated broken
applications and requires obligation-specific verifier failures. The separate
[durability supplement and reference solutions](durability/README.md) add Durable
Task execution, controlled worker crashes, recovery qualification and baseline
regression checks. All of this material remains outside participant G0 fixtures.

## Hold/control and evolution preparation

The maintainer-only [milestone-to-test matrix](evolution/test-matrix.md) maps
G0–G3 and the independent fresh/aged H/L probes to visible examples, hidden
checks, reference behavior and deliberate defects. It also records contract
decisions and the implementation/qualification sequence. The shared
[contract bundle generator](evolution/contracts/README.md) provides active-only
public supplements, wire/seed schemas and examples for both conditions. It is a preparation
plan. The [E1 quantity-limit references and qualification](evolution/e1/README.md)
implement G1 in both conditions while retaining G0. The [E2 cancellation references](evolution/e2/README.md)
add G2 with cumulative G0/E1 checks and cancellation qualification. The
[E3 quarantine references](evolution/e3/README.md) add G3 with cumulative checks
and quarantine qualification. H/L references, acceptance-breadth review and
campaign admission remain outstanding.

## Follow-up probes

The separate [single/batch API validation specification](probes/portable-validation/protocol.md)
defines single-item/batch API validation reuse followed by a shared input-rule change.
The [PV1 batch references](probes/portable-validation/pv1/README.md) implement its
first step with independent qualification. The [PV2 request ID limit](probes/portable-validation/pv2/README.md)
adds the shared 64-UTF-16-unit input rule and its qualification. The
[typed-input SDK stage](probes/portable-validation/typed-input/README.md) replaces
the Cohesive input predicates with declared constraints and a shared validator while preserving PV2. These separate
probes do not extend the existing pilot matrix.

The next [API outcome/binding probe specification](probes/api-outcomes/protocol.md)
defines AO1 and its [planned test matrix](probes/api-outcomes/test-matrix.md).
Its [AO1 implementation and qualification](probes/api-outcomes/README.md) add
a seeded archived-order rejection in both conditions.

The [model-assisted verification probe (MV1)](probes/model-verification/README.md)
reuses production reservation logic offline in both conditions. Its
[implementation and qualification](probes/model-verification/implementation.md) compares
ordinary and model-assisted input generation against independent assertions and paired faults.

The [Packed order lifecycle pilot](evolution/packed/README.md) compares a Stateless aggregate with a Cohesive machine-bound entity, including offline and PostgreSQL-backed verification.

The [test-authoring pilot](test-authoring/README.md) compares two independently authored regression suites against held-out lifecycle defects.
