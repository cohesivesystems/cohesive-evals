# Publication observation on the migrated warehouse

[SDK issue #1060](https://github.com/cohesivesystems/cohesive/issues/1060) · [SDK PR #1062](https://github.com/cohesivesystems/cohesive/pull/1062) · [Previous trials](../publication-telemetry-361/README.md) · [Unchanged telemetry task](../../tasks/publication-telemetry/task.md)

## Five fresh trials per SDK

All five new submissions used `ObservePublication` without a task-specific prompt hint. Four passed the independent live grader, up from two. The cap still bound every session. The [new rows](results.csv) and [original rows](../publication-telemetry-361/results.csv) use the same measurement rules.

| Cohesive with CLI and MCP | 55be1866 | 4550e414 |
| --- | ---: | ---: |
| Live grades passed | 2/5 | 4/5 |
| Token-budget stops | 5/5 | 5/5 |
| Median charged tokens | 62,257 | 62,164 |
| Median gross tokens | 830,268 | 833,206 |
| Median production LOC change, all submissions | +228 | +241 |
| Median production LOC change, passing submissions | +317.5 | +242 |
| Median test LOC change, all submissions | 0 | +295 |
| Median scan entries, passing submissions | 19,069.5 | 13,715 |

Every passing submission produced five accepted telemetry records and survived two injected search failures. The medians among passes compare different subsets. Use the fixed port below to isolate the source reduction. The original failures include a submission with only inspection utilities. Reading the all-submission LOC median alone obscures that difference. Five trials per revision with a binding token cap provide limited evidence about expected success and no demonstrated token savings.

### Remaining failure

Trial 3 generated a PostgreSQL trigger with `SET id = excluded.id` against a `GENERATED ALWAYS` identity. The inherited rollback probe failed at the scanner UPDATE before reaching rollback. The grader propagated the SQL command error. We classified it manually as [scanner-rollback-update](scanner-failure.json) using the original PostgreSQL error, saved that grade and resumed with the same author patch. A [separate diagnostic replay](diagnosis.json) changed only that assignment to `SET id = DEFAULT`. It passed at 13,713 reads. The original failure remains in the denominator.

### Submitted tests

All five authors added tests. We ran the submitted projects separately from the application grades against clean restored PostgreSQL fixtures with the same vacuum and analyze step. Only trial 4 passed unchanged. Earlier author-side attempts used a relative DLL path or a database without refreshed statistics. The [replay helper](participant_tests.py) passes an absolute application path for trials 1–3 and uses the project defaults for 4–5.

| Trial | Application | Unchanged test replay |
| --- | --- | --- |
| 1 | Pass | Test gateway parsed compressed request bytes as JSON |
| 2 | Pass | Test gateway timed out waiting for the page |
| 3 | Fail | Same PostgreSQL identity error as the live probe |
| 4 | Pass | Pass, 13,639 scan entries |
| 5 | Pass | Test gateway failed compilation with ASP0016 on the request delegate |

For trials 1 and 2, adding only ASP.NET request decompression to the test doubles made both pass on separate copies. Reproduce with `python3.13 participant_tests.py "$ROOT" TRIAL` and append `--decompress` for those two diagnostic runs. Production source and official grades were unchanged. The next useful control is a working Elasticsearch test double with compressed input and a verified migration launch command, holding the SDK and token limit fixed.

## Fixed application comparison

The application is the passing Cohesive trial 3 from #361. Apply the [port](reference.patch) to that submission with the new SDK. Keep the SQL capture, source labels, collector and page contract. Compare with the same application before changing its publication binding. This is a manual positive control, excluded from the fresh author results.

Before, the target needed to re-read the page in the same snapshot as its source and own transient retry accounting. The binding passed a custom target to the publisher.

```csharp
.PrepareIndex(reader, Locations, new PickPageTarget(db, reader, target, corrections));
```

After, the target receives the result of the SDK's own page read. The application supplies two callbacks.

```csharp
var binding = Materialization.DefinePerInput(new("warehouse/picks"), Eligible)
    .PrepareIndex(reader, Locations, target);
Index = new PostgresPerInputIndex<Entry[]>(db, binding)
    .WatchMapped<Stock>()
    .WatchMappedThrough<Line, Ticket>(line => line.OrderId, parentKeyColumn: "order_id")
    .ObservePublication<WarehouseCorrections.Source>(WarehouseCorrections.Pending, corrections.Indexed)
    .PublishOnDemand(e => e is ElasticMaterializationTransportException { Retryable: true }
        or NpgsqlException { IsTransient: true }, TimeSpan.FromMilliseconds(100));
```

Pending reads the source in the page's read-only snapshot. Indexed receives a typed receipt and stages the metric in the dirty claim transaction. The exporter retries the stored record separately. This uses the existing single-outstanding-edit-per-site workload. The API cannot infer application trace headers, edit selection or what to do when writes coalesce. See the [SDK contract](https://github.com/cohesivesystems/cohesive/blob/4550e414/src/adapters/Cohesive.Adapters.Postgres/README.md#observe-active-publication).

| Nonblank application lines | Before | After |
| --- | ---: | ---: |
| PickPageTarget.cs | 50 | 0 |
| Publication.cs | 70 | 71 |
| WarehouseCorrections.cs | 80 | 80 |
| All production source | 1,555 | 1,506 |
| Change from 1,240-line starter | +315 | +266 |
| Test change | 0 | 0 |

The application change shrank by 49 lines (15.6%). This count includes nonblank comments. PostgreSQL logical scan entries fell from 19,069 to [13,730](reference.json) and [13,721 on replay](replay.json). All three runs passed the same checks. These single-application observations do not estimate a general speedup.

SDK investment is separate. Commit [4550e414](https://github.com/cohesivesystems/cohesive/commit/4550e414) changes physical lines including blanks and comments. The PostgreSQL adapter added 122 and removed 5. Discovery added 12 and removed 3. Tests added 137, the shared compiled example 42 and documentation 31.

## Fresh author protocol

The [frozen inputs](pins.json) pin the runtime, CLI, MCP, package snapshot and controller. The [new package set](dependency-manifest.json) is a local prerelease. The existing harness verifies the same task, application source, database, search snapshot and test oracle. The request does not mention ObservePublication. Every fresh author starts from the unsolved #361 migration reference, with only package references and locks updated. The port is never in the author tree.

Use the previous Cohesive [trial order](order.json) and the same GPT 6.2 Sol controller, inherited effort, 45 minutes and 60,000 uncached input plus output tokens. Notification overruns are retained. The repeat runs serially following coordination with #354. Compare cohorts descriptively. The original submissions were authored earlier and other configurations were interleaved. SDK and discovery changed together, so this does not isolate a documentation effect.

## Reproduction

Use Python 3.13 and the private original #361 workspace (ORIGINAL), an empty repeat workspace (ROOT), and the original pinned exec server (BINARY). Start in this campaign directory. Set PYTHONPATH as in [#351](../warehouse-capture-351/README.md), with the current eval checkout and its publication-telemetry task directory first. Use the original source stores and patches rather than regenerating logical database dumps. The private application trees and author transcripts remain outside the repository.

1. Place the 4550e414 package files and dependency-manifest.json under ROOT/feed and the matching CLI and MCP publishes under ROOT/tools as for #351. Package version is 0.1.0-eval.4550e414. Use the manifest SHA-256 as MANIFEST.
2. Run `python3.13 stage.py "$ROOT" "$ORIGINAL" "$MANIFEST"`. Export the package snapshot using the suite's PackageSnapshot.cs with the matching CLI assemblies and ROOT/trees/cohesive-mcp/work. Move packages.json from that tree to ROOT.
3. Run `python3.13 check_tools.py "$ROOT"`. Compare the CLI and MCP results with [parity.json](parity.json). The exact same SDK signature and compiled snippet must be available over both paths.
4. Run `python3.13 reference.py "$ROOT" "$ORIGINAL"`. This checks the baseline trial patch, applies the port and regrades on clean stores. For a fresh run save the passing grade object from ROOT/replay.json as ROOT/reference.json. The recorded initial control was independently built before the replay.
5. Run `python3.13 repeat.py "$ROOT" "$BINARY" prepare "$ORIGINAL"`, compare ROOT/pins.json with the published pins, then run `python3.13 repeat.py "$ROOT" "$BINARY" batch`. This dispatches five paid sessions. A resumed batch skips frozen results and audits them against the archived patches and usage records.
