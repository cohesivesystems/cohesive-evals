# Cohesive warehouse reference with a hosted staged import

[Eval #346](https://github.com/cohesivesystems/cohesive-evals/issues/346) revisits [historical import](../historical/README.md) and [search cutover](../search-cutover/README.md) using [SDK PR #1026, pinned at d590f739](https://github.com/cohesivesystems/cohesive/tree/d590f73968dc823268678bd95944ba800449fecb). Both passed the original live graders and separate fault runs. These are hand-built references on one local host. The previous sessions, token limits, SDK feeds and pilot scores are unchanged.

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

### Native mutable capture for [#1014](https://github.com/cohesivesystems/cohesive/issues/1014)

The [previous bridge](https://github.com/cohesivesystems/cohesive-evals/blob/89df6d1c/benchmarks/order-fulfillment/tasks/native-warehouse/bridge.sql)
joined location onto lines and used two triggers to upsert a signal table. The application
now keeps the original line shape and read view. Direct stock and assignment watches remain.

```csharp
.Watch<Ticket>(new("public", "picking_assignment"))
.Watch<Stock>(new("public", "picking_stock"))
.WatchThroughMutable<Line, Ticket>(new("public", "picking_line"), "order_id", "order_id",
    new SqlQualifiedTable("public", "cohesive_orders"))
```

Both line and order writes carry an order ID. PostgreSQL triggers installed by the SDK append
the old and new IDs in the writer transaction. The publication worker resolves committed
IDs through the current assignment. The assignment trigger independently queues old and new
locations. Before promotion the SDK locks every declared writer and checks both queues.

The caller declares all writers and the one-hop equality explicitly. This example relies on
a global assignment primary key and non-null text keys. A missing assignment has no current
page and a later assignment insert queues its location. The queue can grow during outages.
Switching from the previous binding requires a fresh baseline. The qualification uses a fresh
restore and never attaches to a publication created by the bridge.

[The extra probe](probe.py) holds a P016 line edit uncommitted, moves P016 from A to B and
observes both pages through HTTP and Elasticsearch. Only after B contains P016 does the line
writer commit. The now-ineligible order must disappear from B. Restoring the line and assignment
checks both locations again. The negative control drops the native line trigger after activation
and verifies that P018 remains stale on both interfaces. The SDK regression separately holds a
writer across promotion, rejects trigger drift on restart and replays a lost indirect replacement.

### Mapping and startup validation for [#1015](https://github.com/cohesivesystems/cohesive/issues/1015)

The [previous mapping](https://github.com/cohesivesystems/cohesive-evals/blob/852f10cc/benchmarks/order-fulfillment/tasks/native-warehouse/TicketCommands.cs#L53-L58) selected nine fields explicitly. The warehouse now reuses the SDK's existing snake_case convention. Only the assignment identity differs.

```csharp
var rows = new PostgresEntityMappingConvention(JsonNamingPolicy.SnakeCaseLower, "Id", "Tenant");
b.Entity(Assignments, rows.For(Assignments, "public", "picking_assignment")
    .Identity(x => x.Id, "order_id").Build());
b.Entity(Lines, rows.For(Lines, "public", "picking_line").Build());
```

The staged worker runs `ValidateCreateMappingsAsync` before creating the job table or starting the import. The catalog check uses the INSERT conflict target on each create table. The cursor is updated and keeps its independent batch key. The migration still supplies the tenant and version columns and both scoped unique indexes. A global primary key alone would produce 42P10 on the previous worker. No global-ID fallback or automatic index repair is enabled.

To reproduce each negative control, restore the original historical input separately and install **one** wrong index before starting the unchanged binary. The migration uses IF NOT EXISTS, so a name alone cannot establish compatibility.

```sql
-- First restore
CREATE UNIQUE INDEX assignment_scope ON picking_assignment(order_id);
-- Second restore
CREATE UNIQUE INDEX line_scope ON picking_line(id);
```

Both starts failed with the expected table and scoped key, leaving zero historical assignments, lines and matches. Restoring independently matters because startup installs the other index. These checks cover schema drift at startup. Later DDL and business constraints can still invalidate a write.

| Application files | Earlier SQL repair | Atomic edc11b97 | Hosted a92ac289 | Typed 2927ef7a | Convention c36162aa | Native d590f739 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| HistoryImport.cs | 93 | 98 | 33 | 21 | 21 | 21 |
| TicketCommands.cs | — | 75 | 59 | 58 | 57 | 57 |
| **Import total** | **93** | **173** | **92** | **79** | **78** | **78** |
| Search worker, target and capture SQL | 123 | 90 | 90 | 90 | 90 | 68 |

The mapping block shrank from six lines to four and the file gained one namespace import. The SDK added a net 59 production lines for the validation change, including XML documentation. The hosted versions each add three lines in Program.cs. The earlier SQL repair uses one batched statement.

Native capture replaces 23 lines of application SQL with one net additional C# line (67 to 68). The two SDK production files grew by a net 131 nonblank lines including XML docs. Combined warehouse code went from 168 to 146 lines.

Counts include comments and SQL and exclude blank lines, host and relation wiring patches, inherited code, project files and tests. These file counts measure author-visible code and cannot estimate token usage or model success.

## Evidence

[Recorded run](results.json) includes staged hashes, images, binary digests, observations and four negative controls. The SDK tests also use negative and noncontiguous ordinals, a lost response and a stale row after pause. The following are single-run functional observations.

| Check | Observed |
| --- | --- |
| Two six-second rate windows | 79 tickets at 16/s and 24 at 4/s. Pause persisted at 105. |
| Restart at 128/s | All 1,024 imported, exact first 50 on cold read and legacy credit retained. |
| Deferred assignment commit failure | Zero assignments, lines and matches. After restart, 1,024 of each and cursor at 1,024. |
| Initial write block and live cutover | Reads continued. Stock converged in 120 ms and both sides of a move in 235 ms. |
| Cold application with PostgreSQL paused | Four external reads, including an independently written diagnostic page. |
| [Indirect edits and lost checkpoint](probe.py) | Line and order changes visible in 171 and 108 ms. After the overlapping move, the line change was visible in 104 ms. B advanced through versions 9, 10 and 11. One retained claim drained, with identical logical content after replay. |

The search fault targets the SDK's private dirty table using its target-derived schema. The original repair's fault targets a different table. Both defer a failure until after the external replacement and check claim retention and replay. The ordinary live graders are unchanged.

## Replay

Use Python 3.13, .NET 10 (tested with 10.0.402), Docker, the images recorded in the evidence, NuGet dependencies and a clean trusted SDK checkout. Start at the eval repository root. Choose a new output root and keep the historical output for search.

```sh
set -e
out=$(mktemp -d)
git -C ../cohesive fetch origin pull/1026/head
git -C ../cohesive worktree add --detach "$out/sdk" d590f73968dc823268678bd95944ba800449fecb
driver=benchmarks/order-fulfillment/tasks/native-warehouse/qualify_native.py
python3.13 "$driver" historical "$out/sdk" "$out/run"
python3.13 "$driver" search-cutover "$out/sdk" "$out/run"
```

The driver verifies all 14 inherited C# files against the archived historical checkpoint before applying the new edits. It publishes trusted code locally with SDK project references, then runs it in the isolated grading container. This does not qualify a released NuGet feed. The import migration runs on startup. Search restores the successful import dump. The SDK installs native capture on startup. Each fault uses a fresh restore. Compare the output and input dump digests within a run. New dumps need not reproduce identical bytes.

For the negative controls use disposable copies. Remove the AddLine transition invocation from the historical command and require `atomic-progress` with assignments present and zero lines or exact matches. Separately use a good completed import and append `DROP TRIGGER signal_line ON picking_line;` to the search migration. The indirect probe must fail `converge-B` with P018 still present on both interfaces. Build and setup failures cannot demonstrate either defect.
