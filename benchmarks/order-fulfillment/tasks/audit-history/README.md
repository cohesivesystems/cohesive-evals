# A1 · Committed order history

[Request](task.md) · [Checks](checks.py) · [Conventional results](results.json) · [Cohesive PostgreSQL](cohesive-results.json) · [Cohesive Cosmos](cosmos-results.json) · [Issue #401](https://github.com/cohesivesystems/cohesive-evals/issues/401)

This development qualification starts from the [repaired cancellation application](../remainder/README.md). The conventional PostgreSQL, Cohesive PostgreSQL and Cohesive Cosmos references use the same independent HTTP checks. These are reference implementations, with no author sessions. The v1 graph and scores stay frozen. [A2](../audit-attribution/README.md) adds actor and source attribution.

## SDK audit before the change

Source audit at `d3e74a51`. The archived [Cohesive repair](../remainder/repairs/cohesive.patch) predates this revision. The original participant pins remain frozen.

| Capability | Implication for A1 |
|---|---|
| [Transition evidence](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/Cohesive.Transitions/Execution/TransitionDecision.cs#L345-L440) records actual writes, their values and changed paths. [Decisions](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/Cohesive.Transitions/Execution/TransitionDecision.cs#L474-L528) also carry machine movements. | A proposed edit can be inspected offline. Multiple writes can cancel each other out. Compare the initial and final visible values and wait for the surrounding transaction to succeed. |
| [Entity history](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/Cohesive.Storage/EntityReconstitution.cs#L5-L32) retains complete replacement actions. [Marten](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/adapters/Cohesive.Adapters.Marten/README.md#one-commit-boundary) can enlist the append in a repository transaction, with either row or stream authority. | State authority suffices for an audit use case. Replaying a stream can rebuild state, but its actions can include unchanged decisions. The public timeline needs an opening boundary, explicit field selection and summaries. |
| [Prepared PostgreSQL transitions](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/adapters/Cohesive.Adapters.Postgres/PostgresLocalTransaction.cs#L61-L80) reject a history attachment. [Atomic Process binding](https://github.com/cohesivesystems/cohesive/blob/d3e74a51366840a2c49f66107dc308ada6ae72aa/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs#L219-L228) calls the same preparation method. | The cancellation repair applies order and stock transitions under one local transaction. Adding a history binding to that registration fails at setup. Logging on a successful inner transition would be premature if the later credit or commit fails. |

## PostgreSQL references

| Responsibility | Conventional | Cohesive [147e7120](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-147e7120) |
|---|---|---|
| Rollout and capture | [Migration](reference/migrate.sql) creates a history table, copies opening rows and installs an order trigger. | [Host](cohesive/history.patch) passes the configured order runtime to `storage.Entity(orderRuntime, mappings.Orders)`. `BindAsync` installs the table, opening copy and trigger before serving. |
| Public changes | [Endpoint](reference/Audit.cs) compares consecutive snapshots and formats each field. | Five typed selectors set the public names, order and labels. The SDK computes deltas and renders summaries. The host chooses the partition and maps missing orders to 404. |
| Transaction boundary | One order write per command in this workload. | Multiple writes to the same subject in one transaction collapse to the final visible state. SDK tests cover this additional case. |

Both capture updates inside the writer's transaction. Neither changes the release, shipping or cancellation handlers. The [SDK installation](https://github.com/cohesivesystems/cohesive/blob/147e7120fbd5286f951c5a2012e8470ca6d064dc/src/adapters/Cohesive.Adapters.Postgres/README.md#transactional-entity-audit) takes a table write lock and requires DDL privileges. Repeat startup validates the installation. Use stable keys and logical deletion. Changing the visible layout requires an explicit migration. The reference uses the default 1,000-snapshot read bound for this small workload.

## Moving the Cohesive reference to Cosmos

The [Cosmos overlay](cosmos/placement.patch) keeps the same five field selectors, labels, order transitions, `IEntityAuditReader` and history endpoint. The [entity runtime](cohesive/history.patch) declares `EntityRuntime.For(domain.Orders).Audit(...)` once. Passing that runtime to the [Cosmos repository](cosmos/CosmosStores.cs) enables capture at construction. Only the pre-upgrade fixture uses a runtime without audit. The host obtains the reader from `orderStore.Audit` on Cosmos and `persistence.Audit(domain.Orders)` on PostgreSQL.

| Concern | Cosmos reference |
|---|---|
| Opening | The [fixture](cosmos/CosmosFixture.cs) copies the pre-audit orders, inventory and reservations from a verified restore through unenrolled repositories. PostgreSQL stops before the HTTP host starts. Existing orders supply the opening snapshot until the first enrolled write persists it. |
| Atomicity | [Repositories](cosmos/CosmosStores.cs) share a single container and logical partition. Cancellation executes the original transitions, stages both replacements with concurrency tokens and commits the resulting audit documents and stock credit together. Concurrent conflicts retry up to eight times. |
| Failure witness | The [test overlay](cosmos/rollback.patch) appends a duplicate create after the staged writes. The grader requires a conflict on that final operation, then checks history, stock and balances before and after restart. |
| Coverage | Only enrolled Cosmos writers participate. The SDK rejects a demand for direct-writer capture. The PostgreSQL trigger also captures direct table updates. |

The [Cosmos adapter](https://github.com/cohesivesystems/cohesive/blob/147e7120fbd5286f951c5a2012e8470ca6d064dc/src/adapters/Cohesive.Adapters.Cosmos/README.md#transactional-entity-audit) requires stable subjects and retained snapshots. This reference assumes immutable reservation links during cancellation and uses one emulator client per host. It covers application restarts on the same emulator. It does not establish multi-region consistency, cross-partition cancellation, or migration of already recorded history. The placement changes to reservation queries and cancellation are separate from the cost of enabling audit.

## Qualification

The runner checks the repaired [conventional source](../ranked/evidence/conventional/checkpoint.json) and [Cohesive C# files](../ranked/evidence/cohesive/checkpoint.json) against the next stage's seals. Each starts with its own earlier database verified by digest, because the next stage has already cancelled the order. Both fixtures add a second order and private markers before installing history. Each order has a three-unit reservation and seven units available on its own SKU.

For Cohesive the runner verifies the release manifest and packages, relocks offline and applies the [existing generator compatibility change](../dual-approval/adoption/explain/commitment-pause/authoring/registration-trial/partition/starter.patch). The first fixture failed schema validation because `private_note` was undeclared. The [pre-upgrade mapping](cohesive/private-field.patch) now includes that [fixture field](cohesive/fixture.sql), which the audit policy omits. Both parent balances must pass before rollout.

| Order | Opening | Later checks |
|---|---|---|
| `legacy` | One shipped, two remaining, one released | Defer a [failure](rollback.sql) to commit after both writes. A sequence witnesses the fault across rollback. Verify no new entry or credit, restart, retry and repeat after migration. |
| `sample` | Three remaining, none released | Reject shipment, repeat the existing hold, grant two, ship one and cancel two. After shipment both orders have identical state but distinct histories. |
| New order | Created through HTTP after rollout | Empty history with the initial draft snapshot, retained across restart and migration. |

The grader uses fixed expected balances and literal summaries. At each checkpoint it compares the full history, shipping state, reservation balance and available stock. Two successful cancellations leave nine units available on each SKU. The [Cohesive fault](cohesive/rollback.sql) uses the same witness and failure point as the conventional fault.

The runner compiles four defective conventional servers and two defective servers per Cohesive placement. Each must fail its designated assertion. A build error, a missing fault witness or a fixture failure cannot count as detection.

| Defect | Required assertion |
|---|---|
| Swap before and after in the structured field | `grant/fields` |
| Repeat an entry | `grant/count` |
| Describe the new value twice | `grant/summary` |
| Expose a private note | `opening/envelope` |
| Cohesive policy includes private note | `opening/opening` |
| Cohesive policy labels allowance as remaining | `grant/summary` |

## Restore regression

The next step upgrades a database that already contains edits. Restoring that database into a
fresh PostgreSQL cluster exposed transaction ID reuse. The first later write could overwrite an
older edit. [The regression](https://github.com/cohesivesystems/cohesive/blob/147e7120fbd5286f951c5a2012e8470ca6d064dc/src/Cohesive.Tests/Postgres/EntityAuditTests.cs)
forces a collision and requires two committed changes while still coalescing the later transaction's
two updates. The trigger now pairs the transaction ID with a transaction-local UUID.

## Reproduce

Run from the repository root with Python 3.11, the pinned .NET SDK, cached NuGet packages and the existing Docker fixtures. Cosmos also needs the pinned vNext emulator image in [qualify.py](qualify.py) and the [client dependencies](cosmos/packages.lock.json) in the local NuGet cache. Use a fresh temporary directory outside the checkout.

```sh
export PYTHONPATH="$PWD"
tasks=benchmarks/order-fulfillment/tasks
scratch=$(mktemp -d)
python3.11 "$tasks/build.py" "$scratch/pair"
gh release download eval-sdk-147e7120 --repo cohesivesystems/cohesive --dir "$scratch/feed"
python3.11 "$tasks/audit-history/qualify.py" "$scratch/pair" "$scratch/conventional"
python3.11 "$tasks/audit-history/qualify.py" "$scratch/pair" "$scratch/cohesive" --sdk "$scratch/feed"
python3.11 "$tasks/audit-history/qualify.py" "$scratch/pair" "$scratch/cosmos" --sdk "$scratch/feed" --cosmos
```

Each output directory contains `results.json` and the full inherited cancellation log in `retained.json`. Each variant restores a private copy of its opening archive. New dumps can have different binary hashes. Compare the parent inputs, observations and control names.

All three references passed 15 history checkpoints and 310 inherited observations across two serial schedules and three races. The inherited races check cancellation behavior. The history schedule checks serial edits, rollback, restart and retry. All eight control runs failed at their designated assertions. The same two policy defects run on both Cohesive placements.
