# Warehouse telemetry at 40,000 charged tokens

[Experiment #396](https://github.com/cohesivesystems/cohesive-evals/issues/396) · [SDK #1107](https://github.com/cohesivesystems/cohesive/issues/1107) · [Previous 60K run](../publication-trace-395/README.md) · [Task](../../tasks/publication-telemetry/task.md)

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
```

The batch validates inputs before each exposure and reuses existing submissions when resumed. Use replay_telemetry.py with ROOT and slot numbers after each grade. Append :dll to a slot if the submitted .NET executable requires the application DLL path. Tests use fresh disposable restores with VACUUM ANALYZE. Node replays build the app offline and run new or changed test files only. Test results do not affect independent grades.
