# Tagged publication and HTTP fixture

[Evaluation #375](https://github.com/cohesivesystems/cohesive-evals/issues/375) · [SDK #1070](https://github.com/cohesivesystems/cohesive/pull/1070) · [Previous five trials](../publication-observation-1060/README.md) · [Frozen telemetry task](../../tasks/publication-telemetry/task.md)

## Five fresh submissions

All five used CaptureContext and PublicationContext.SetAsync. All four submitted test projects used ElasticPublicationFixture. One session made no MCP calls. These are adoption results for a bundled SDK and discovery change, not an estimate of the effect of MCP alone.

| Measure | 4550e414 | ca46a6c4 |
| --- | ---: | ---: |
| Independent live pass | 4/5 | 4/5 |
| Test project submitted | 5/5 | 4/5 |
| Own tests passed on replay, per assigned trial | 1/5 | 4/5 |
| Median production LOC added | 241 | 168 |
| Median production LOC added, passing only | 242 | 163 |
| Median test LOC added, all trials | 295 | 249 |
| Median test LOC added, submitted projects only | 295 | 249.5 |
| Median charged tokens | 62,164 | 60,414 |
| Median gross tokens including cached input | 833,206 | 1,086,042 |
| Stopped at token budget | 5/5 | 5/5 |
| Median scan entries on passing trials | 13,715 | 13,613 |

[Five new rows](results.csv) and [five historical rows](../publication-observation-1060/results.csv) share the [pins](pins.json) for GPT-6.2 Sol, CLI controller, execution server, packet, database, search store, grader and budget. Only the packages, matching discovery and derived locks changed in the starter. The budget is 60,000 uncached input plus output tokens, checked at usage updates, so individual sessions can overshoot. All ten hit the limit. Gross usage rose by 30%. There is no demonstrated token saving. LOC counts nonblank task changes outside the SDK and is a size proxy. We did not test comprehension.

| Trial | Live grade | Submitted tests on isolated replay | Test scan entries |
| --- | --- | --- | ---: |
| 1 | Pass | Pass | 13,972 |
| 4 | Pass | Pass | 12,905 |
| 3 | Pass | Pass | 13,858 |
| 2 | HTTP 500 on a tagged PUT | Missing | — |
| 5 | Pass | Pass | 14,073 |

Trial 2 created a command with db.CreateCommand(query) and later set its Connection and Transaction. An unchanged replay reproduced System.NotSupportedException because a data-source command cannot be rebound. A [diagnostic copy](diagnostic.patch) constructed the command on the open connection and passed with 13,687 reads. The original grade stands. The next discovery example should show command construction, tagging, execution and commit together.

## Fixed application port

[Previous trial 4](../publication-observation-1060/results.csv) passed both grading and its own tests. We kept its assertions, payload and exporter, ported the capture and test gateway, then relocked the test project offline. [Full diff](reference.patch).

| Nonblank source lines | Before | After | Saved |
| --- | ---: | ---: | ---: |
| Whole production application | 1,481 | 1,388 | 93 |
| Production change from 1,240-line starter | 241 | 148 | 93 |
| Tests | 270 | 226 | 44 |
| Combined task change | 511 | 374 | 137 |

Before, the application installed four triggers, maintained a pending edit table by location and consumed its matching row in the claim transaction.

```csharp
.ObservePublication<CorrectionTelemetry.Source>(
    CorrectionTelemetry.ReadEdit, CorrectionTelemetry.Stage);
```

After, the SDK carries context through direct and indirect queues. The transaction-local writer defaults to scanner. The application still owns the collector contract and outbox dispatcher.

```csharp
.CaptureContext<Line>("line")
.CaptureContext<Stock>("stock")
.ObservePublication("warehouse", "scanner", CorrectionTelemetry.Stage);
```

```csharp
await PublicationContext.SetAsync(tx, "warehouse", parent.ToString(),
    version.ToString(), "api", started, ct);
await using var update = new NpgsqlCommand(query, connection, tx);
```

The previous ASP.NET double handled gzip decompression, product headers, PUT, GET, the collector and fault injection. The replacement uses the same loopback HTTP calls and keeps the assertions in application code.

```csharp
await using var doubles = new ElasticPublicationFixture(
    "warehouse-pick-pages-milli", "warehouse-pick-pages-milli-g1");
doubles.FailWrites("W8", 2);
doubles.FailExports();
```

The official [control](reference.json) passed with 13,505 PostgreSQL scan entries (previously 13,523). The application tests passed with 13,639. Two additional patch replays verified byte-for-byte equality before grading. The [first](replay-first.json) reported one retry for W88 when the HTTP relay saw only a 200. The [second](replay-second.json) passed with 13,506 entries. The SDK counts classified transient replacement exceptions. The relay observes HTTP responses and cannot prove whether a failure occurred before a request reached it. The mismatch is unresolved. Both replays are separate from the five fresh submissions.

## Reproduction

Follow [the previous campaign](../publication-observation-1060/README.md#reproduction) for the private workspace, SDK export and Python paths. Use the matching CLI and MCP plus 0.1.0-eval.ca46a6c4 and [this manifest](dependency-manifest.json). Keep the original #361 workspace as ORIGINAL and #1060 workspace as PREVIOUS. Run from this directory.

1. Run `python3.13 ../publication-observation-1060/stage.py "$ROOT" "$ORIGINAL" "$MANIFEST"` and export the package snapshot as before.
2. Run `python3.13 check_tools.py "$ROOT"` and compare [tool evidence](parity.json). Run `python3.13 reference.py "$ROOT" "$PREVIOUS"` to replay the port. Save the grade object from replay.json as ROOT/reference.json. Investigate any failed control before dispatch.
3. Use `python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" prepare "$ORIGINAL" 375` and then `python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" batch 375`. The selector is explicit for both steps.
4. Run `python3.13 participant_tests.py "$ROOT" TRIAL` for each submitted test project. Build the test executable and launch it from the workspace root on a separate restored database with refreshed statistics. Trial 1 requires that working directory. A preliminary dotnet run --project launched in the project directory and failed to find the application DLL.
