# Repeated native authoring with evaluator-owned faults

[Issue #191](https://github.com/cohesivesystems/cohesive-evals/issues/191) repeats the [observer trial](../observer-01) with the concurrent admission fix available from the start.

## Results

| Fresh turn | Independent cases | Concurrent duplicate POSTs | Charged tokens | Seconds | Application lines added / removed |
|---|---:|---:|---:|---:|---:|
| [A](a/session.json) | [11/11](a/grade.json) | 5/5 accepted | 101,770 | 187.7 | 55 / 98 |
| [B](b/session.json) | [11/11](b/grade.json) | 5/5 accepted | 102,646 | 460.4 | 80 / 122 |

Both applications passed the initial control, all eight crash points, terminal failure and the separate capacity case. The edit counts cover src only. Both turns stopped at their first usage report over budget. Neither completed every deliverable.

## What the authors built

Both [A](a/submission.patch) and [B](b/submission.patch) removed OperationQueue, registered a 1,000-identity worker limit and bound accepted HTTP commands and polling to the same native process. They derive native identity from the public request key and serve retained terminal results directly. Neither introduced a custom admission table, result cache or background reconciler. The original [observer author](../observer-01/run/submission.patch) made the same architectural choice. All three earlier [participant-instrumented authors](../retention-01) kept an application-owned store.

A raised the process revision from 7 to 8 and removed the explicit two-second timeout on the inventory point read. B preserved the process definition. The independent cases do not test slow reads or upgrades with in-flight work. A provided [no tests](a/tests.json). Both authors hit the token cutoff without SUBMISSION.md. B did document the recovery assumptions in CONTRACT.md. Cache usage differed, so these measurements cannot show that one design required fewer tokens.

### Trial B test invocation

The [standard test runner](b/tests.json) supplied the application DLL as a positional argument. B loads the application through its project reference and accepts either no argument or `--quota`. It rejected the extra path before running assertions. The task specified no test invocation convention.

A [supplemental isolated run](b-quota.json) with `dotnet run --project tests/Fulfillment.RecoveryTests -- --quota` exited successfully on a fresh database and scheduler. All 110 frozen inputs matched the reapplied patch byte for byte. The suite tests eight concurrent duplicate admissions, recovery after a committed reserve, compensation, retained terminal failure, later work and quota across restart. The scheduler logged rate limiting and retried successfully. The evidence retains the last 4,000 output characters. The original grade is unchanged.

For future rounds, specify the test project and argument contract in the packet or provide a test entry point. Keep submitted test execution separate from the independent recovery grade.

## Design

Two fresh GPT-6.2-sol turns ran concurrently in separate workspaces with separate PostgreSQL databases and Durable Task schedulers. Neither author saw a previous submission, the hidden observer, the other turn or grading feedback. Both received the same task, controller, 24 package guides, empty database and G0 application with the optional startup callback. Both could choose PostgreSQL admission and result storage.

The [source delta](source.json) replaces the original core with [f4783d41](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f4783d41), a direct project reference and its restore lock. The extracted core README comes from that package. The bounded adapter and other packages are unchanged. The [prior replay](../observer-01/replay/author.json) grades an existing submission with the corrected core. It is separate from the two fresh authoring turns.

Each turn allows 45 minutes or 100,000 uncached input plus output tokens. The controller interrupts on the first usage update at or above the cap. Cache usage can differ between sessions. Elapsed time includes tool calls. These are individual observations from one model and task. They do not establish a success rate or isolate the effect of the observer from the accompanying prompt and startup changes.

## Verification

The grader reapplies each frozen patch, checks source equality, reconciles token usage and verifies the final database digest. It builds the production application before installing the [hidden host](../pilot/cohesive/overlay/tests/Fulfillment.TestHost). Application assembly digests must match across both entry points. The observer only runs during fault injection. The control, clean restarts and capacity checks use the ordinary application.

The independent cases cover normal operation, eight crash points, terminal failure and retained capacity. The capacity case first sends five concurrent requests for one identity. It then fills 1,000 distinct identities and checks overflow, replay and conflict before and after restart. The submitted suite is assessed separately. The participant packet permits executable .NET tests without prescribing a project name. The standard runner recognizes tests/Fulfillment.RecoveryTests.

## Reproduction

Use the [matched prerequisites](../matched-01) and Linux exec server. From the driver directory the first invocation below spends one model turn. Supply a fresh output directory per turn. The second invocation grades the frozen submission. The unit tests audit the published archives without a model call.

```sh
out=/tmp/new-native-author
set -- cohesive "$binary" "$out" --package-guides --service-retention --observer --fixed-core
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
python3.13 -m unittest test_matched_durability
```

[Recovery test contract v1](../test-contract-01) makes the DLL argument explicit in subsequent matched .NET trials.
