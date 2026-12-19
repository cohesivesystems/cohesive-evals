# I1 · Accept a partner order once

[Issue #403](https://github.com/cohesivesystems/cohesive-evals/issues/403) · [Product request](task.md) · [Checks](intake_checks.py) · [Runner](qualify_intake.py) · [Evidence](conventional-results.json)

Start from [A2](../audit-attribution/README.md). This is the incoming order branch.
It does not inherit the later historical or event sourcing implementations.

Two partners send exactly the same ID, revision, SKU and quantity. The first
partner loses its acknowledgement. A local operator packs that order before a
later retry. The second partner submits four requests concurrently.

| Point | New orders | New reservations | Available | Stock activity |
|---|---:|---:|---:|---|
| Invalid orders and aborted commit | 0 | 0 | 7 | None |
| A loses acknowledgement | 1 | 1 | 5 | Partner A debits 2 |
| Restart, retries, conflicts and local pack | 1 | 1 | 5 | Unchanged |
| B submits, then both retry after restart | 2 | 2 | 3 | Partner B debits 2 |

## Reference and fault boundaries

[The conventional reference](conventional/PartnerOrders.cs) claims the partner,
external ID and revision with a unique insert. The receipt retains the accepted
SKU, quantity and local ID. A concurrent conflict waits for the winning transaction,
then reads and compares the original payload. Losing or rejecting a new reservation
rolls back the claim. The winner uses the existing stock rule and Stateless submit
command, A2 attribution and a single PostgreSQL transaction. The deferred foreign
key requires the new order to exist at commit.

- The [commit fault](fixture/rollback.sql) fires only when the order, reservation
  and stock debit are visible together. A sequence survives rollback. Compare all
  application rows and row versions to the pre-attempt snapshot.
- The [fixture](fixture/identity.patch) supplies synthetic identities. It intercepts
  the completed 200 body and aborts the connection. The client must get no response
  bytes. Only the verifier reads that original receipt. The retry sends the original
  partner request without a local ID.
- Verify counts directly, then read each order's origin, reservation, history,
  activity and shipping state through the API. Replay and conflicts must leave
  every persisted row untouched. The submitted opening is not an edit.
  Run the inherited A2, A1 and cancellation schedules on separate restores.

| Deliberate fault | Required observation |
|---|---|
| Create a hidden extra order on retry | `restart/no-writes` |
| Commit an order outside the failing transaction | `abort/rollback` |
| Create an extra order during acceptance | `lost/effects` |
| Collapse both partners into one source | `partner-b/distinct` |
| Ignore a changed quantity | `restart/conflict` |
| Spoof the actor | `/inventory/sample-stock/attribution` |

The reference passed on both restored inputs. All six controls failed at their
required observations. The final run retained 12 A2 and 15 A1 checkpoints plus
310 cancellation observations across five schedules.

An initial fixture used environment names with hyphens. The host did not receive
the partner credentials and returned 401. The rerun uses underscore names.
Only a compiled implementation failing its named observation counts as detection.

## Cohesive capability audit

At [59c0d449](https://github.com/cohesivesystems/cohesive/tree/59c0d449),
[Integrations](https://github.com/cohesivesystems/cohesive/blob/59c0d449/src/Cohesive.Integrations/README.md)
can lower acquire, publish and settle requests into a Process. The compiler
explicitly leaves transactional publication and receipt reconciliation to the
binding. I1 is a synchronous push. Acquisition and the acknowledgement are the
HTTP exchange. A cursor-based ingestion flow becomes relevant in I2.

The A2 domain already has a stock reservation transition, a reservation creation
transition and an order lifecycle. [PostgreSQL atomic execution](https://github.com/cohesivesystems/cohesive/blob/59c0d449/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs)
can combine a locked change with creates. An insert conflict alone cannot prove
that a prior request had the same payload. Keep the accepted source revision and
payload with the transaction.

The [transition compiler](https://github.com/cohesivesystems/cohesive/blob/59c0d449/src/Cohesive.Transitions/Compilation/TransitionStaticCompiler.cs#L251-L252)
rejects creation on a machine-bound entity. The next SDK step is to establish the
initial Draft configuration, run the existing Submit movement and persist the
result as a single opening. Test invalid initial states, rollback and duplicate
creation before qualifying the Cohesive reference. A separate committed draft
would violate the fault contract.

The 21 ingestion definition tests and 24 machine binding tests passed on the
pinned SDK. The suite [explicitly expects this creation attempt to fail](https://github.com/cohesivesystems/cohesive/blob/59c0d449/src/Cohesive.Tests/Machines/EntityMachineBindingTests.cs#L306-L315).

## Reproduce

Use the [A2 prerequisites](../audit-attribution/README.md#reproduce). From the
repository root, keep the A2 scratch directory and use a fresh I1 output path.

```sh
export PYTHONPATH="$PWD"
tasks=benchmarks/order-fulfillment/tasks
scratch=$(mktemp -d)
python3.11 "$tasks/build.py" "$scratch/pair"
python3.11 "$tasks/audit-attribution/qualify_activity.py" "$scratch/pair" "$scratch/conventional" --store conventional
python3.11 "$tasks/partner-orders/qualify_intake.py" "$scratch/conventional" "$scratch/intake"
```

The evidence uses the archived A2 candidate and its original dumps. A separate
run on the archived H1 input produced the same I1 observations. The H1
previous-project seal checks the source before any H1 modifications.
Dump hashes vary by run. No author sessions or changes to v1 scores.
