# Cohesive warehouse reference with a hosted staged import

[Eval #346](https://github.com/cohesivesystems/cohesive-evals/issues/346) revisits [historical import](../historical/README.md) and [search cutover](../search-cutover/README.md) using [SDK PR #1019, pinned at 2927ef7a](https://github.com/cohesivesystems/cohesive/tree/2927ef7a36dd225acbdad51bfe15e78085630f1f). Both passed the original live graders and separate fault runs. These are hand-built references on one local host. The previous sessions, token limits, SDK feeds and pilot scores are unchanged.

## What moved into the SDK

[TicketCommands.cs](TicketCommands.cs) declares one `Process.Atomic` per immutable ticket. The first transition locks the cursor and checks the batch, Running state, expected count and ordinal. Each create must succeed or roll back the cursor along with the other writes. [HistoryImport.cs](HistoryImport.cs) keeps the additive warehouse migration and chooses the HTTP path. The SDK host owns durable status, rate, pause and resume, selection and local pacing.

The source must be complete before admission and remain immutable. Use one worker per source and trusted tenant with a dedicated cursor table. Running batches proceed in key order. Rates are single-worker ceilings, with no distributed limit or catch-up burst. An unexpected failure stops the worker. Restart the host against the same database to select from committed progress. The application supplies its own authorization. This fixture runs on an isolated loopback network and trusts its one local partition.

### Before and after #1016

The [previous worker](https://github.com/cohesivesystems/cohesive-evals/blob/0fc9dffb/benchmarks/order-fulfillment/tasks/native-warehouse/HistoryImport.cs) selected rows, invoked the application and delayed the next read in a handwritten loop. The [prior run](https://github.com/cohesivesystems/cohesive-evals/blob/0fc9dffb/benchmarks/order-fulfillment/tasks/native-warehouse/results.json) remains pinned to edc11b97.

The [first hosted version](https://github.com/cohesivesystems/cohesive-evals/tree/c6aae583/benchmarks/order-fulfillment/tasks/native-warehouse) registered the singleton and worker separately, declared a rate DTO and mapped four endpoints by hand. The application also decoded each row.

```csharp
return new(storage, ImportTicket, new("warehouse", "local"),
    (_, _) => ValueTask.FromResult(true), TimeSpan.FromSeconds(5), new("public", "picking_history"),
    static (position, row) => new(position, (string)row["order_id"], (string)row["location"],
        (int)row["priority"], (string)row["sku"], (int)row["quantity"]), maximumRate: 128);
```

The current version checks constructor names and types at startup, maps `OrderId` to `order_id` and injects the selected position. It uses the same five-second timeout. The explicit reader remains available for nonstandard schemas.

```csharp
// TicketCommands.Bind
return new(storage, ImportTicket, new("warehouse", "local"),
    authorize: (_, _) => ValueTask.FromResult(true),
    source: new("public", "picking_history"), maximumRate: 128);

// Program and HistoryImport.MapAsync
builder.Services.AddStagedImport(new TicketCommands().Bind);
app.MapImport<TicketInput>("/picking-imports/{batch}");
```

The shared transition stays visible in the domain process. There is no separately advancing ingestion ledger.

```csharp
var accepted = await process.TryTransition(Advance, row.Position.BatchId, row.Position);
if (!accepted) return false;
await process.Transition(Assign, row.OrderId, row);
await process.Transition(AddLine, row.OrderId, row);
return true;
```

[Publication.cs](Publication.cs) binds the inherited typed relation to `ElasticPerInputDocuments` and `PostgresPerInputIndex.PublishOnDemand`. The SDK owns durable change tracking, initial scan, replacement, acknowledgment, retry of classified errors and alias promotion. The host ranks the complete eligible set with ordinal ties, serves from PostgreSQL during the build and remembers activation once observed. On restart the first status or page request checks the durable active generation. The disconnected test verifies reads after the cold status check. Starting a host with PostgreSQL unavailable is outside this test.

[bridge.sql](bridge.sql) supplies a location-bearing view for lines and a transactional signal for line and order changes. It locks the corresponding assignment before resolving its location. Stock and assignment changes use native direct watches. The signal table stores one key per touched location. It contains no delivery progress. The extra probe covers sequential changes, leaving concurrent reassignment versus line writes for SDK qualification.

| Application files | Earlier SQL repair | Atomic edc11b97 | Hosted a92ac289 | Typed 2927ef7a |
| --- | ---: | ---: | ---: | ---: |
| HistoryImport.cs | 93 | 98 | 33 | 21 |
| TicketCommands.cs | — | 75 | 59 | 58 |
| **Import total** | **93** | **173** | **92** | **79** |
| Search worker, target and capture SQL | 123 | 90 | 90 | 90 |

Typed binding and grouped routes remove 13 application lines (14%) from the first hosted version and 94 (54%) from the original atomic version. The SDK import implementation grows from 228 to 382 nonblank lines across six production files including XML documentation. The two hosted versions each add three lines in Program.cs, including the new namespace import in the typed version. The earlier SQL repair uses one batched statement.

Counts include comments and SQL and exclude blank lines, host and relation wiring patches, inherited code, project files and tests. These file counts measure author-visible code and cannot estimate token usage or model success.

## Remaining SDK work

- [#1014](https://github.com/cohesivesystems/cohesive/issues/1014) would allow indirect capture through mutable assignments and views. The current `WatchThrough` requires an immutable parent. A move changes both pages.
- [#1015](https://github.com/cohesivesystems/cohesive/issues/1015) tracks validation of PostgreSQL conflict targets. The first attempt failed at runtime with 42P10. The two global primary keys did not satisfy the scoped insert targets. The working migration retains those keys and adds defaulted tenant and observation version fields plus two scoped unique indexes. This requires schema privileges on the warehouse tables.

## Evidence

[Recorded run](results.json) includes staged hashes, images, binary digests, observations and two isolated negative controls. The SDK tests also use negative and noncontiguous ordinals, a lost response and a stale row after pause. The following are single-run functional observations.

| Check | Observed |
| --- | --- |
| Two six-second rate windows | 90 tickets at 16/s and 24 at 4/s. Pause persisted at 115. |
| Restart at 128/s | All 1,024 imported, exact first 50 on cold read and legacy credit retained. |
| Deferred assignment commit failure | Zero assignments, lines and matches. After restart, 1,024 of each and cursor at 1,024. |
| Initial write block and live cutover | Reads continued. Stock converged in 102 ms and both sides of a move in 195 ms. |
| Cold application with PostgreSQL paused | Four external reads, including an independently written diagnostic page. |
| [Indirect edits and lost checkpoint](probe.py) | Line and order changes visible in 160 and 90 ms. B advanced through versions 5, 6 and 7. One retained claim drained, with identical logical content after replay. |

The search fault targets the SDK's private dirty table using its target-derived schema. The original repair's fault targets a different table. Both defer a failure until after the external replacement and check claim retention and replay. The ordinary live graders are unchanged.

## Replay

Use Python 3.13, .NET 10 (tested with 10.0.402), Docker, the images recorded in the evidence, NuGet dependencies and a clean trusted SDK checkout. Start at the eval repository root. Choose a new output root and keep the historical output for search.

```sh
set -e
out=$(mktemp -d)
git -C ../cohesive fetch origin pull/1019/head
git -C ../cohesive worktree add --detach "$out/sdk" 2927ef7a36dd225acbdad51bfe15e78085630f1f
driver=benchmarks/order-fulfillment/tasks/native-warehouse/qualify_native.py
python3.13 "$driver" historical "$out/sdk" "$out/run"
python3.13 "$driver" search-cutover "$out/sdk" "$out/run"
```

The driver verifies all 14 inherited C# files against the archived historical checkpoint before applying the new edits. It publishes trusted code locally with SDK project references, then runs it in the isolated grading container. This does not qualify a released NuGet feed. The import migration runs on startup. Search restores the successful import dump and installs the bridge before startup. Each fault uses a fresh restore. Compare the output and input dump digests within a run. New dumps need not reproduce identical bytes.

For the negative controls use disposable copies. Remove the AddLine transition invocation from the historical command and require `atomic-progress` with assignments present and zero lines or exact matches. Separately use a good completed import and append `DROP TRIGGER signal_line ON picking_line;` to the search migration. The indirect probe must fail `converge-B` with P018 still present on both interfaces. Build and setup failures cannot demonstrate either defect.
