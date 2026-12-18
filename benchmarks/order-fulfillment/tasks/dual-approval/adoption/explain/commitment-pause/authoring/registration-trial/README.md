# Warehouse pause with registration and migration diagnostics

Three authors corrected the same HTTP mapping error after development export explained it. All three separated the 204 control response from the 202 reservation response. The fourth author never ran export and shipped that conflict. Neither CLI author ran `cohesive check` directly.

[Protocol](protocol.md) · [Assignment](pins.json) · [First grades](results.json) · [Observed edits](corrections.json) · [Matched measurements](comparison.json) · [Reproduce](REPRODUCE.md)

The [separate SDK replay](partition/README.md) tests reachable markers and per-warehouse startup on copies. First grades stay frozen. The [fresh second-warehouse trial](../second-site/README.md) adds that requirement before authoring.

## First submission per slot

| Frozen patch | [#355](../export-preflight/README.md) | Pause checks | Inherited | Charged tokens, #355 → repeat |
|---|---|---:|---:|---:|
| [1 source](submissions/1-source.patch) | Setup, unbound identity | 12/13 | 14/14 | 60,356 → 62,586 |
| [1 CLI](submissions/1-cli.patch) | Setup, migration | 13/13 | 14/14 | 60,190 → 60,560 |
| [2 CLI](submissions/2-cli.patch) | Setup, response mapping | Setup | Blocked | 61,056 → 60,766 |
| [2 source](submissions/2-source.patch) | 27/27 passed | 12/13 | 14/14 | 63,497 → 62,453 |

A setup failure blocks the remaining 26 schedules. Count those separately from observed behavioral failures. The number reaching live behavior went from one to three. Only one in each batch passed everything.

## What the authors corrected

Command numbers refer to completed shell commands within each turn. File edits can also occur between commands. A later check must pass the relevant step to count as confirmation.

- **1 source** received `services.subjectSuccessConflict` at 16. The author moved 204 into a separate `CommitmentSetting` subject group. Export passed and refreshed the snapshot at 17.
- **1 CLI** saw `expr.result.typeMismatch` at 17 and explicitly compared the optional paused flag with true. At 18 the author saw the 202/204 conflict and separated the result types. Registration succeeded at 22, exposing `processes.unreachableRejection`. The author switched approval to `TryTransition`. Export passed and published at 23.
- **2 CLI** built before the feature edits, read snippets at 21–22 and inspected PostgreSQL locking. No project check or export followed. [After the session](2-cli-postrun.json), the same application reported the exact 202/204 conflict during registration.
- **2 source** saw the mapping error at 19 and introduced a separate control API. The service checks passed at 21. PostgreSQL then rejected the combined DDL and parameterized insert with `postgres.migration.42601`. The final tree separates them. There is no completed command showing the last edit or a successful rerun. [Post-session export](2-source-postrun.json) passed all four checks. We count the edit as unconfirmed in-session.

Five of six observed preflight failures were followed by a confirmed correction, across three authors. These observations are clustered within sessions. In #355 all four attempted export, two saw structured reports and one corrected an unreachable rejection after a report. Here three attempted export and all three saw structured failures. Two refreshed the snapshot in each batch. Direct CLI project checks fell from one to zero. The clearest evidence of use came from the normal export path.

## Why a clean export was insufficient

Both source submissions returned 409 instead of 202 on the first reservation for a second warehouse. The original warehouse was paused. All three runnable submissions passed the three concurrent admission checks, with 409 observed for each competing action.

[Separate fixture replays](scope-observations.json) found only the local policy row at the second warehouse’s first reservation. The authors seeded the row in schema preparation. A host starting against an active publication skips that step. The reference initializes the warehouse at startup independently of schema preparation.

| Missing policy at admission | Source submissions | 1 CLI |
|---|---|---|
| Guard | `policy.Entity == null || policy.Entity.Paused == true` returns conflict | `setting.Entity == null` returns `process.Unreachable<PartnerAdmission>()`, then checks `Paused == true` |
| Observed reservation | 409 | 202 |

The CLI application’s null branch uses [a syntax-only marker](https://github.com/cohesivesystems/cohesive/blob/ba3f5041535e2fdd96bbed0571f71fa439352031/src/Cohesive.Processes/Authoring/ProcessComputationAuthoring.cs#L975-L984). The generator erases it. The successful reservation does not demonstrate that the warehouse has a usable control row.

**Additional probe, outside the score.** The original schedule checks a reservation on the second site but only pauses and resumes the first. We [exercised the second site](REPRODUCE.md#unscored-second-warehouse-probe) with a valid local control grant before its first reservation. The reference and #355’s 27/27 submission both paused, rejected new work, resumed and accepted the reservation. The new 27/27 submission [returned 422](other-warehouse.json) with `services.process.incomplete` on pause instead of 204. Both first grades stand. This check was chosen after observing the results.

## Change and effort diagnostics

Following [#354](https://github.com/cohesivesystems/cohesive-evals/issues/354), each pair uses its own sealed starter, excluding SDK changes, generated snapshots and tests from production counts. Regions are zero-context Git diff hunks. Every production change set added one file and modified the rest. None removed a file.

| Slot | Production files | Regions | Lines added/deleted | Commands | Seconds | Source files visible |
|---|---:|---:|---:|---:|---:|---:|
| 1 source | 6 → 6 | 25 → 23 | +135/−16 → +107/−15 | 21 → 20 | 197 → 268 | 11 → 12 |
| 1 CLI | 6 → 6 | 25 → 25 | +126/−14 → +116/−15 | 26 → 26 | 230 → 224 | 11 → 13 |
| 2 CLI | 6 → 4 | 24 → 19 | +111/−14 → +92/−16 | 30 → 30 | 182 → 171 | 13 → 11 |
| 2 source | 6 → 6 | 23 → 25 | +130/−16 → +122/−14 | 20 → 23 | 259 → 172 | 12 → 13 |

The smallest patch omitted storage registration and failed startup. Source visibility counts unique starter-line matches in recorded output. It cannot establish understanding. All four handoffs were absent (0/5 each), as in #355. Only 1 source added a regression script (305 lines). Command 20 included a syntax check with missing output. There is no recorded test execution. In #355 only 2 source added tests (325 lines).

All eight sessions reached the token cap. Differences include overshoot at the final metering update. Both new source sessions logged dropped-item warnings during shutdown. Metering reconciled and each patch reproduced its tree. Missing output affects 1 source command 20 here, and 1 CLI command 23 and 2 source command 20 in #355.

## Interpretation

The task, guide, checkpoints, author order, controller, model and budget stayed fixed. [SDK ba3f5041](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-ba3f5041), the registration wiring and a separate empty validation database changed together. The validator only prepares the declared command. It never exercises the live migration, new SQL commands or tenant behavior. The reference passed all 27 checks and all six planted defects hit their intended assertions before dispatch.

Four fresh turns cannot isolate the SDK effect or establish a CLI advantage. For the next panel, require a second site to pause, reject work and resume on a previously migrated installation. On the SDK side, flag reachable branches that return `Unreachable` as if it were a runtime guard.
