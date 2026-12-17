# Publication observation on the migrated warehouse

[SDK issue #1060](https://github.com/cohesivesystems/cohesive/issues/1060) · [SDK PR #1062](https://github.com/cohesivesystems/cohesive/pull/1062) · [Previous trials](../publication-telemetry-361/README.md) · [Unchanged telemetry task](../../tasks/publication-telemetry/task.md)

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
