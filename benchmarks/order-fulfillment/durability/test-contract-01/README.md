# Native .NET recovery test contract v1

[Issue #194](https://github.com/cohesivesystems/cohesive-evals/issues/194) follows [Trial B](../observer-02#trial-b-test-invocation). That submission accepted an optional quota flag. The runner supplied a DLL path the task had never mentioned. The executable rejected the argument before reaching its first assertion.

## Entry point

New matched .NET tasks specify the executable test project and commands. The [driver](../../full-stack/driver/matched_durability.py) generates the task instructions and invocation from the same constants. After building the application, it runs these commands from the workspace root.

```sh
dotnet build tests/Fulfillment.RecoveryTests/Fulfillment.RecoveryTests.csproj -m:1
dotnet run --no-build --project tests/Fulfillment.RecoveryTests/Fulfillment.RecoveryTests.csproj -- "$PWD/src/Fulfillment.Application/bin/Debug/net10.0/Fulfillment.Application.dll"
```

The executable accepts one absolute application path, starts and stops its own application, runs its default assertions and exits zero on success. It has 300 seconds. Test execution receives an empty PostgreSQL database via ConnectionStrings__Orders and a fresh scheduler hub via ConnectionStrings__Scheduler. The runner supplies no fault injector or seed to the submitted tests. A suite using the ASP.NET shared framework can reference Microsoft.AspNetCore.App through FrameworkReference when needed for offline restore.

A missing project is ungraded. A test project restore or compilation failure is recorded as a build failure with the test-project phase. An expired test deadline is a timeout. A nonzero process exit is a failed command and can precede any assertion. The runner never retries with guessed arguments. The independent HTTP and crash cases have their own grade.

Historical dispatches retain the combined build and run command. The checks below deliberately exercise the new command on frozen submissions without changing any original grade. TypeScript retains npm test.

## Fresh Cohesive trial

The [independent grade](run/grade.json) passed all 11 cases, including eight crash points, terminal failure and capacity. All five concurrent duplicate requests returned 202. The [submitted suite](run/tests.json) passed on the declared command without an extra flag. This single run demonstrates compatibility. It cannot establish how often the instructions prevent invocation errors or whether other models will follow them.

The [dispatch](run/dispatch.json) matches [B](../observer-02/b/dispatch.json) except for the test instructions. The [author](run/session.json) reached 100,779 charged tokens at the first report over the 100,000 limit after 688.9 seconds. The frozen [submission](run/submission.patch) includes migration and test instructions, an executable suite and its lockfile.

The application uses Cohesive's accepted-process endpoint, request-based identity, native result reads and the 1,000-instance retention limit. The suite uses PostgreSQL locks to hold work pending across process kills and a constraint to force a reserve failure. It checks overflow and replay after restart by default. The independent evaluator controls the precise admission and dispatch crash points.

## Frozen submissions

| Original submission | Result with v1 |
| --- | --- |
| [Conventional .NET](../matched-01/conventional) | [Passed](matched-01-conventional.json) |
| [Cohesive](../matched-01/cohesive) | [Passed](matched-01-cohesive.json) |
| [Cohesive with package guides](../discovery-01/run) | [Offline restore failed with NU1101](discovery-01-run.json) |
| [Cohesive with retention](../retention-01/run) | [Passed](retention-01-run.json) |
| [Fixed core B](../observer-02/b) | [Argument rejected before assertions](observer-02-b.json) |

Trial B previously [passed with its own quota flag](../observer-02/b-quota.json). These five checks measure compatibility with the command. None of these authors saw the v1 instructions.

## Reproduction

Use the [fixed-core setup](../observer-02#reproduction) and Linux exec server. From the driver directory the first invocation below spends a new model turn. The second invocation grades the frozen submission. The unit tests audit the archives offline.

```sh
out=/tmp/new-test-contract
set -- cohesive "$binary" "$out" --package-guides --service-retention --observer --fixed-core
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
python3.13 -m unittest test_matched_durability
```

For each historical check, use the original staged workspace and empty database matching the dispatch digests. Apply the recorded patch to a disposable copy of the starting workspace. Call dotnet_grade on that copy with the pinned SDK image, tests=True, the original arm and stage, and legacy_tests=False. Each record identifies the source archive and patch digest. Output is limited to the last 4,000 characters per command.
