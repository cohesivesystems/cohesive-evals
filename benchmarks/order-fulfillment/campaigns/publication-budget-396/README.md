# Warehouse telemetry at 40,000 charged tokens

[Experiment #396](https://github.com/cohesivesystems/cohesive-evals/issues/396) · [SDK #1107](https://github.com/cohesivesystems/cohesive/issues/1107) · [Previous 60K run](../publication-trace-395/README.md) · [Task](../../tasks/publication-telemetry/task.md)

## Results

[Per-trial results](results.csv) and [token attribution](activities.csv) cover all 20 sessions. Counts include every trial. Medians below use independently passing applications so that a missing submission cannot earn efficiency credit. LOC is net nonblank added lines. Reads are scan entries under each starter's physical design.

| Configuration | Independent | Submitted suite | Budget stops | Charged | Gross | Production LOC | Test LOC | Reads | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Cohesive #395 | 4/5 | 2/5 | 4/5 | 41,490 | 639,939.5 | 116.5 | 137 | 13,658 | 141.4 |
| Cohesive outbox | 5/5 | 4/5 | 5/5 | 40,495 | 523,070 | 43 | 159 | 13,678 | 149.6 |
| Native Alchemy | 5/5 | 5/5 | 1/5 | 37,414 | 478,082 | 113 | 160 | 7,262 | 185.3 |
| Raw SQL Alchemy | 5/5 | 5/5 | 5/5 | 41,808 | 440,778 | 109 | 219 | 6,712 | 211.9 |

All 19 passing grades recorded five exports and two injected search failures. Including the early exit changes control medians to 41,118 charged, 598,896 gross and 116/116 production/test lines. Both Cohesive arms hit the threshold on every passing trial. Small differences in charged usage include crossing overshoot. Only native Alchemy repeatedly finished below budget. Five trials cannot establish a general correctness advantage.

All five updated applications used PublicationOutbox and all five suites called ReadByTableAsync. Every updated session issued a Cohesive CLI command referencing PublicationOutbox. There were zero MCP tool calls across the 20 sessions. The SDK change reduced median added production code by 63% among passing applications. The SDK commit itself added 271 and removed 15 lines including tests and docs. The raw SQL arm remained competitive and had the lowest median scan count. This task supplies no evidence for an extra SQL penalty.

### Diagnosis

* Control slot 15 stopped after five inspection commands at 8,833 charged tokens, explicitly reporting no implementation. The unchanged starter timed out on --migrate before behavioral grading. No tests were submitted. Slot 7 failed offline test restore (NU1101 for Microsoft.Extensions dependencies). Slot 8 failed test compilation (CS1061 for Item3 on a pair). The latter two passed independent grading.
* Outbox slot 19 passed independent grading. Its submitted suite required the failed payload at the very next request. Four follow-up replays on a copy logging only response status and equality to the first payload produced three passes and one reproduction. The reproduction returned 503, four 204s for other records, then 204 for the exact original payload. Ordering by due time permits this during backoff. Keep the original failure. A reusable assertion should match a later accepted payload by exact bytes without requiring adjacency.
* All ten Node replays ran changed tests without skips. Slot 12 included a separate database role probe excluded from test execution. Slot 17 ran with --integration to exercise its full scenario.

### Token attribution

Mean charged tokens per independent pass using the #384 heuristic, rounded. Input follows the previous action, output the current one. Mixed batches stay mixed. The categories are especially imprecise for Node shell commands, so use the CSV for diagnostics only.

| Activity | #395 | Outbox |
|---|---:|---:|
| Source inspection | 8,448 | 7,545 |
| Database inspection | 3,368 | 5,713 |
| SDK discovery | 3,732 | 4,750 |
| Edits | 4,361 | 5,320 |
| Verification | 2,373 | 2,826 |
| Mixed | 9,574 | 7,548 |

The smaller production patch left room for more test code. Discovery and database inspection still account for about 10.5K charged tokens together on the new arm. Test a focused fixture command returning candidate rows, per-table reads and a retry assertion next. Hold the runtime fixed to separate discovery effects.

## Design

Five [randomized blocks](order.json) contain four fresh GPT-6.2 Sol sessions each. Within each block two isolated workers process the shuffled slots, then wait for all four grades before starting the next block. Seed 396 fixes the order. Each session gets 45 minutes or 40,000 uncached input plus output tokens. Usage updates can cross the threshold. Gross tokens include cached input.

* Cohesive control uses the exact #395 application packages, tools, starter, database and search archives.
* Cohesive outbox starts from the same application code with refreshed SDK dependencies and CLI/MCP examples at d5eaab20. The [SDK manifest](dependency-manifest.json) and [qualification](parity.json) bind these inputs.
* Native Alchemy and raw SQL Alchemy use their original #361 online quantity implementations and corresponding archives. Their executable checks are [native](alchemy-native-control.json) and [raw](alchemy-control.json). The framework and physical stores differ across languages. Each configuration starts from its own qualified application.

The [pins](pins.json) retain task and harness digests, model, controller, time and budget settings, dependency trees and store identities. The two Cohesive conditions share the same tool inventory and inspection configuration. The change combines runtime and discovery, so a difference cannot identify the effect of either alone. Comparisons to historical 60K runs also include differences in time and concurrency.

## Reference implementation

The [private control patch](control.patch) is excluded from author inputs. The application decides which fields to export. A hosted PublicationOutbox stores serialized JSON inside the existing receipt transaction and posts it separately. The worker requires HTTP 204, retries with bounded backoff and permits at-least-once delivery across an ambiguous commit. Disabled endpoints skip new exports. The per-table scan meter emits schema, relation and both read counters from one sample.

| File | #395 lines | #396 lines |
|---|---:|---:|
| CorrectionTelemetry.cs | 126 | 20 |
| Program.cs | 68 | 71 |
| Publication.cs | 80 | 81 |
| Test Program.cs | 230 | 232 |

These file lengths include blanks. The independent [control grade](reference.json) passed with 13,500 scan entries. The separate participant suite passed with 13,706. Session LOC measures nonblank lines added net of the starter using the existing sizes helper. Tests and production are reported separately. This excludes dependency and SDK implementation costs.

## Reproduction

Use Python 3.13, the #395 private environment and the same pinned execution server. ROOT/control395 holds independent copies of the #395 trees, stages, tools and packages.json. ROOT/typescript holds #361 trees and stages. Run the existing telemetry.py wire controls for alchemy and alchemy-native there. ROOT itself holds the new SDK feed, tools and original inspection export. Follow the [#395 setup](../publication-trace-395/README.md#reproduction) with d5eaab20, a fresh #361 stage, updated package snapshot and control.patch applied to the previous reference on the new dependency tree. Relock its test project.

```sh
python3.13 ../publication-runtime-386/preflight.py "$ROOT" "$PREVIOUS" --outbox
python3.13 ../publication-context-375/participant_tests.py "$ROOT" control
python3.13 matched.py "$ROOT" "$BINARY" prepare
python3.13 matched.py "$ROOT" "$BINARY" batch
python3.13 replay_telemetry.py "$ROOT" 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17:integration 18 19
python3.13 summarize.py "$ROOT" .
```

The batch validates inputs before each exposure and reuses existing submissions when resumed. Use replay_telemetry.py with ROOT and slot numbers after each grade. Append :dll to a slot if the submitted .NET executable requires the application DLL path. Tests use fresh disposable restores with VACUUM ANALYZE. Node replays build the app offline and run new or changed test files only. Test results do not affect independent grades.
