# Independent Lean fulfillment service

Can an independent Lean service reproduce the [G0 contract](../../conditions/conventional/CONTRACT.md)
over real HTTP and PostgreSQL? This development probe runs all eight public routes.
It uses no Cohesive SDK or Rust host. The two scored fixtures, task packets and grading rules stay unchanged.

## Run from the repository root

Install Python 3.13, Git, Docker, elan and a native build toolchain. The Lake project
pins Lean 4.37.0 and a specific [SDK revision](https://github.com/tacitresearch/lanes/tree/edee378fbfd910a2b35c8ecd9c1f1fbdea193d29). The upstream checkout specifies 4.37.0-rc1.
Use the committed manifest with the project's release toolchain. The first build
needs access to fetch the SDK. The verifier expects the PostgreSQL image in Docker's local cache.

```sh
docker pull postgres:17.10-alpine3.24
case_dir=cross-layer/order-fulfillment
PYTHONPATH=. python3.13 -B "$case_dir/probes/lean-service/verify.py" \
  "$case_dir/artifacts/lean-service-$(date +%s)"
```

Use a fresh output directory. The runner builds with warnings as errors, checks
[theorems and their axioms](Checks.lean), starts a disposable loopback database
container, and runs three independent services in sequence. Each uses offline
`FULFILLMENT_SETUP=1` and `--seed FILE` against a fresh database. There is no
HTTP reset. Only use this anonymous host locally. The runner retains logs and
observations in the output directory and removes the container on exit.

## Inspect the application

- [Orders.lean](Orders.lean) declares tables and the command family. A command that
  mutates a business row inserts its step receipt in the same transaction.
  The reservation check precedes inventory lookup, which precedes quantity
  validation. Zero and negative quantities reach the domain decision.
- [Orders/Web.lean](Orders/Web.lean) uses typed routes. The admission response
  prints the polling link from the same route that matches it. Details and
  availability read one snapshot, check a 1,001st row, order by UTF-16 code
  units and apply the byte limit to each encoded projection separately.
- [Main.lean](Main.lean) interprets the command sequence with one FIFO worker.
  A mutex protects admission identity, conflict checks, capacity and retained
  results. No transaction runs under that mutex. Duplicate admissions replay
  even when full. A later domain rejection compensates the stock debit.
  A physical failure or ambiguous commit ends the operation with a retained 500.
  The worker does not resubmit an uncertain write.

## Evidence and limits

[verify.py](verify.py) reuses the [public tests](../../conditions/conventional/tests/contract_tests.py),
[sequential model](../../verification/invariants.py) and
[capacity assertions](../../durability/pilot/capacity.py). The [recorded run](evidence/report.json)
binds results to source hashes, executable, dependency and database image.
Compare [observations](evidence/observations.json) as decoded JSON. Formatting and
Unicode escaping in evidence files can differ.

| Check | Result |
|---|---|
| HTTP regression | All 52 observations matched both saved C# baselines, including compensation, rejection precedence, sorting and both read limits. The initial run exposed the router's default text 404. The router now returns an empty 404 for an unmatched path such as `/seed`. |
| Sequential model | Seeds 17, 83 and 251 ran 60 commands each. Direct SQL reads of inventory and reservations matched the model and both saved reports. Compensation produced both reserve and release receipts. |
| Final receipt fault | A temporary check constraint rejects the reservation receipt. The line insert rolls back. Stock stays at 1 of 3, the order stays Submitted and both earlier receipts survive. Removing the constraint and replaying the request retains the failed operation. |
| Host capacity | A Unicode blank ID is rejected. 1,000 distinct identities are admitted. The next gets an empty 503. Replay and conflict still work at capacity. |

The proofs cover the actual debit function and the result route given a decoded
method and path. They say nothing about the HTTP decoder, database driver or
scheduler. The live checks sample the contract. They do not establish equivalence
for all inputs. The SDK rejects unsafe slug segments and uses its own JSON number
parser. Alternate numeric spellings and arbitrary encoded paths are outside the
comparison. The view materializes a bounded row count before checking encoded
size, so the byte limit does not bound peak memory.

Admission and polling live in one process. A database receipt alone cannot recover
the queue. Independent-intent races, restart recovery, provider outages, sustained
load and comparative performance remain unqualified. This is a G0 development
result and carries no benchmark score.
