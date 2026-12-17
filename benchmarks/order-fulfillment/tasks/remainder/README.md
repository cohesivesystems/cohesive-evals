# Cancel the unshipped remainder

[Product request](task.md) · [Independent ledger](oracle.py) · [Live grader](grade.py) · [Matched runtime](matched/README.md) · [Authoring pilot](matched/AUTHORING.md)

Each arm inherits its own frozen first-session database. Conventional carries its submitted source. Both Cohesive arms received the existing qualified partial-release implementation as a **maintainer repair** after those submissions were frozen. All three applications passed the same 33 release observations before preparing these archives.

The evaluator added one stock item and its original three-unit reservation to the existing held order. The application released two units, shipped one and restarted. All arms read one authorized unit, two remaining, the same three-unit reservation and seven available. Each retained database archive and its source manifest is recorded under [evidence](evidence/).

The ledger enumerates all four reachable states and 12 edges from this fixture under one-unit shipment, cancellation and restart. The live grader runs both explicit serial orderings and three simultaneous races, each from its own restored database, then checks retry schedules after restart. Either legal race winner passes. The unchanged parent is the negative control.

[Lean and Rust qualification](lean-rust/README.md) covers the same serial, race, retry and eligibility checks on a PostgreSQL checkpoint with both stock-write and commit failures. It is a separate maintainer run.

## Fresh sessions

| Arm | Elapsed | Reported total tokens | Frozen result |
|---|---:|---:|---|
| Conventional | 54.6 s | 104,316 | Added both endpoints and a transaction, then failed on upgrade. The new database constraint rejected the pre-existing packed order. |
| Cohesive | 25.3 s | 129,491 | Source unchanged. Balance returned 404. |
| Cohesive + MCP | 16.1 s | 100,622 | Source unchanged. Balance returned 404. |

All three sessions hit the same token rule as the preceding task. The conventional failure occurred before the grader could exercise a race. Each arm's frozen patch, controller events and final database are under its evidence directory. No arm passed the cancellation task during its authoring session.

**Post-session conventional repair.** Allowing a null cancellation marker on existing orders fixed the migration. The same frozen grader then passed both serial schedules, three concurrent races and all scheduled post-restart retries (310 named observations). [Repair](repairs/conventional.patch) · [Observed outcomes](evidence/conventional/repaired-grade.json)

**Inherited release coverage.** Separate offline execution checked all 468 bounded command edges and 64 reproducible 32-command fuzz traces against each actual starting domain. Including the paths needed to reach each edge, the evaluator compared 3,452 intermediate outcomes per arm. Conventional executed the domain's Stateless-backed Apply method. Both Cohesive arms used Transition Assurance to execute the declared transitions. These checks qualify the repaired starting checkpoint.

**Post-session native repair.** Both native arms apply the same [model and adapter change](repairs/cohesive.patch) with their own carried database. The repaired host locks the order, applies its typed cancellation and credits its reservation SKU in one PostgreSQL transaction. It reads the reservation through the existing typed query in that transaction. The SDK release is [75fecb77](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-75fecb77). The [repair builder](repair_native.py) verifies published package hashes and restores offline.

All three repaired hosts passed 310 race and retry observations plus the eligibility controls. A deferred database error after the stock update forced the actual commit to fail. Restart showed one unit shipped, two outstanding and seven available. A retry and its duplicate left one shipped, two cancelled and nine available in every arm.

The native arms reran all 3,452 retained Transition Assurance observations on the new SDK. Their [Simulation Assurance model](offline/CancellationSimulation.cs) exercised 64 deterministic schedules of 32 actions. Exhaustive exploration visited six modeled transaction states and 24 edges. Deliberately splitting the stock credit from the order update violated the claim on begin-cancellation followed by commit. The model covers the specified fixture and commit boundary. The database fault test checks the corresponding application behavior separately.

To reproduce a native repair, run `python3 repair_native.py SOURCE PUBLISHED_FEED WORK` from this directory. Run `grade.py WORK evidence/ARM OUTPUT --sql repairs/cohesive.sql`, then `eligibility.py WORK ARM OUTPUT --sql repairs/cohesive.sql` and `rollback.py WORK ARM OUTPUT --sql repairs/cohesive.sql`. The independent retained and modeled suites use `offline_release.py WORK ARM OUTPUT` and `simulation.py WORK OUTPUT` respectively.

The [integrated SDK rehearsal packet](../driver/evidence/growth-05/remainder-task.md) clarifies the balance read after unpacking. The original packet remains available for earlier runs.

## Local transaction replay

The [typed implementation](repairs/cohesive.patch) uses two prepared transitions on one PostgreSQL registration. Inside `InTransactionAsync`, it reads the order and its reservation with `details.ReadAsync(tx, id, ct)`. The order transition locks and reloads the order before deciding how many units to cancel. Its applied state supplies the quantity for the inventory transition on the same transaction. An unsuccessful stock credit throws, rolling both writes back. A repeated cancellation returns the stored balance. The fixture keeps the original reservation in place throughout.

The application supplies one [additive schema migration](repairs/cohesive.sql). The SDK supplies the locking, updates and version increments for these mapped rows. The [original rehearsal](../driver/evidence/budget-02/remainder/cohesive/submission.patch) handwrote all three. This example uses local state transitions. A workflow that also needs an outbox or durable receipts must include those obligations in its transaction design.

| Application C# | Before cancellation | After | Net added | Generator output after |
|---|---:|---:|---:|---:|
| Conventional Npgsql | 552 | 619 | 67 | 1 |
| Cohesive with handwritten Npgsql | 819 | 945 | 126 | 161 |
| Cohesive with local transitions | 819 | 869 | 50 | 160 |

All three builds passed the same 310 named observations on two serial schedules and three races. The two Cohesive builds used SDK `287ed6fb`. Counts use cloc 2.08 on the application, with source-generator output counted separately using the [existing measurement procedure](../checkpoint/typed-host/README.md#reproduce). The table measures the code in these implementations. This replay involved no new authoring sessions.

**Rollback between writes.** Conventional credits stock first. Cohesive cancels the order first. A database trigger on each implementation's second update checks the first change is visible and marks a PostgreSQL sequence before raising an exception. The marker survives rollback. On restart both arms showed one shipped, two outstanding and seven available. A successful retry and its duplicate left two cancelled and nine available. The original deferred-commit check also passed on both builds.

**Stale writer.** The [SDK client](stale-writer/Program.cs) reads the packed order, cancels it over HTTP, then attempts to restore its original snapshot using its original concurrency token. The repository rejected the write. The order and stock versions went from `(4, 0)` to `(5, 1)` across the retry and stayed there through the stale write and duplicate. Removing the token made the stale write succeed and the grader fail its named assertion. This extra check exercises the Cohesive repository API. [Recorded results](evidence/local-transactions.json)

### Reproduce the replay

Use disposable copies of the [prepared remainder workspaces](../driver/evidence/discovery-01/REPRODUCE.md) with application C# matching the source digests in each arm's `checkpoint.json`. Apply the conventional session patch followed by its repair. For the two Cohesive copies, apply either the typed repair or just the `src/` changes from the handwritten rehearsal. Upgrade both copies with the existing [SDK upgrade helper](../driver/sdk_release.py) and the [release manifest](../checkpoint/lifecycle-authoring/sdk/dependency-manifest.json) (SHA-256 `e119ca079bad03b6297c10bb25c92e225080b8dcdc67513d37befb50ffbafc94`). The recorded package-lock digests identify each build.

From this directory, set `typed`, `conventional` and `manual` to those workspace paths and `out` to an existing results directory.

```sh
python3.13 grade.py "$typed" evidence/cohesive "$out/typed-race.json" --sql repairs/cohesive.sql
python3.13 grade.py "$manual" evidence/cohesive "$out/manual-race.json" --migration-arg=--migrate=true
python3.13 grade.py "$conventional" evidence/conventional "$out/conventional-race.json" --migration-arg=--migrate-only=true
python3.13 rollback.py "$typed" cohesive "$out/typed-second.json" --sql repairs/cohesive.sql --second-write
python3.13 rollback.py "$conventional" conventional "$out/conventional-second.json" --second-write
```

Omit `--second-write` to repeat the deferred-commit fault. The evaluator builds the stale writer separately from the candidate application.

The [additive schema qualification](additive-schema/README.md) tests the cancellation counter on a fresh database, the archived pre-cancellation order, repeat deployment and drift.
