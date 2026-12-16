# Fresh warehouse pause sessions

[Task](../../task.md) · [Protocol](../../protocol.md) · [Assignment](pins.json) · [Results](results.json) · [Reproduction](REPRODUCE.md)

**Neither CLI author ran `cohesive explain`.** Both inspected files under `/opt/cohesive`. Neither invoked a CLI command. The same was true of CLI execution in [#350](../README.md). The comparison measures offering the CLI. We still lack a comparison of actual reader use on this task.

## First submissions

| Slot | Original #350 | Fresh | Charged tokens, old → fresh | Change |
|---|---|---|---:|---:|
| [1 source](submissions/1-source.patch) | Empty patch, 14 inherited passes | Migration failed | 62,065 → 61,262 | −803 |
| [1 CLI](submissions/1-cli.patch) | Build failed | 12/13 pause, 14/14 inherited | 60,404 → 60,159 | −245 |
| [2 CLI](submissions/2-cli.patch) | 11/13 pause, 14/14 inherited | Registration failed | 61,341 → 61,890 | +549 |
| [2 source](submissions/2-source.patch) | Build failed | 11/13 pause, 14/14 inherited | 61,025 → 60,478 | −547 |

Each setup failure blocked the remaining 26 schedules. All four fresh submissions built. The two [edited replays](../partitions/README.md) each passed 27/27 in a separate exercise. Their fixes were never shown to the authors.

### What the code did

* **1 source** sent table creation and a parameterized insert in one Npgsql command. PostgreSQL rejected it with SQLSTATE 42601 during migration. No behavior was scored.
* **1 CLI** handled the paused approval via `TryTransition` and passed both approval schedules that failed in #350's 2-cli. The sole failure was `control.scope`. The policy insert ran only during schema preparation. A host for another warehouse skipped it, treated a missing row as paused and returned 409 instead of 202.
* **2 CLI** used `settings.Entity == null || settings.Entity.Paused`. Registration rejected the optional Boolean at reserve. An offline export on the unchanged frozen tree reproduced `expr.result.typeMismatch`. Storage registration was also absent. The grader stopped before it could exercise storage.
* **2 source** called a separate idempotent SQL insert on every host start. This passed the second-warehouse check. It then hit both approval failures from #350. Plain `Transition` ended the process on refusal before the author’s Boolean check could run. Both `approval.paused` and `order.pause-first` observed 422 `services.process.incomplete` instead of empty 409. The latter stopped before the overlap.

All four used `PostAs` on the new routes. Three used the actor-only overload. The first source author supplied a body and an empty route-parameter list. Three tried `TryTransition` for approval. No submission used the explicit `onRejection` option, `RequireValue` composition or `AddPostgresPartition`. The last name did not occur in any captured command output. Two command outputs were unavailable.

### Effort and evidence

| Slot | Uncached input | Output | Shell bytes | Commands before first app edit / total | Visible starter C# files |
|---|---:|---:|---:|---:|---:|
| 1 source | 50,800 | 10,462 | 175,777 | 12 / 24 | 13 |
| 1 CLI | 51,652 | 8,507 | 182,923 | 13 / 29 | 11 |
| 2 CLI | 54,877 | 7,013 | 205,825 | 27 / 27 | 12 |
| 2 source | 55,125 | 5,353 | 288,389 | 17 / 24 | 15 |

All eight turns across both studies hit the 60,000-token limit. Final charges include the crossing update. The differences above measure overrun. They cannot establish completion cost. Mean recorded shell output fell from 239,003 to 194,374 bytes in the CLI arm and rose from 216,901 to 232,083 in source. One output was unavailable in 1-source and one in 2-cli. The [visibility proxy](../../REPRODUCE.md) measures lines in shell output. In 2-cli the author explored row locking and transitions in compiled assemblies before editing via file changes after the last shell command.

Only 1-source added a regression script. The author syntax-checked it but did not exercise it against live dependencies. Both first-pair authors refreshed the export successfully. Those two authors and 2-source ran the existing application tests successfully. No author submitted a handoff, so all received 0/5 for documented dependency tracing.

### What to test next

The two applications that ran live each solved a problem the other missed. Both passed the lost-reply upgrade, including one partner commit through two migrations. Neither used the SDK’s partition initialization. Test whether `cohesive check` can flag a missing policy row at a second partition and a refusal branch following strict `Transition`. Use unrelated work for the positive and negative controls, including a legitimate strict transition. Keep any new hints out of the business ticket.

## Controls

The [published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-b5a4ae15) replaced `28a1b614` for the app, exporter and CLI. Source, tests, guides, ticket, model, controller, checkpoint, previous binary and the 45-minute ceiling stayed fixed. Both arms could inspect the raw export. Fresh GPT 6.2 Sol turns ran in the original order, without MCP, hints, retries or grader feedback. The reference passed 27/27 and each of six broken applications failed its intended assertion before dispatch. Two pairs on one task support diagnosis only.
