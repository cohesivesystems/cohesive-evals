# Cohesive warehouse reference on edc11b97

[Eval #346](https://github.com/cohesivesystems/cohesive-evals/issues/346) revisits [historical import](../historical/README.md) and [search cutover](../search-cutover/README.md) using [Cohesive main](https://github.com/cohesivesystems/cohesive/tree/edc11b972908fbacb01df3b915b905ab0b158877). Both passed the original live graders and separate fault runs. These are hand-built references on one local host. The previous sessions, token limits, SDK feeds and pilot scores are unchanged.

## What moved into the SDK

[TicketCommands.cs](TicketCommands.cs) declares a single `Process.Atomic` operation per immutable ticket. The first transition locks the cursor, verifies Running and the expected count, and advances progress. Two create transitions insert the assignment and the line. A stale selection can return false with no writes. Any creation or commit failure rolls back the cursor too. [HistoryImport.cs](HistoryImport.cs) retains the HTTP contract, pause and resume, ordered selection and local pacing. A crash requires restarting the host. The configured rate survives restart, while the timer is local to one worker. Different batches do not get a fairness guarantee.

[Publication.cs](Publication.cs) binds the inherited typed relation to `ElasticPerInputDocuments` and `PostgresPerInputIndex.PublishOnDemand`. The SDK owns durable change tracking, initial scan, replacement, acknowledgment, retry of classified errors and alias promotion. The host ranks the complete eligible set with ordinal ties, serves from PostgreSQL during the build and remembers activation once observed. On restart the first status or page request checks the durable active generation. The disconnected test verifies reads after the cold status check. Starting a host with PostgreSQL unavailable is outside this test.

[bridge.sql](bridge.sql) supplies a location-bearing view for lines and a transactional signal for line and order changes. It locks the corresponding assignment before resolving its location. Stock and assignment changes use native direct watches. The signal table stores one key per touched location. It contains no delivery progress. The extra probe covers sequential changes, leaving concurrent reassignment versus line writes for SDK qualification.

| Dedicated feature files | Earlier repair | This reference |
| --- | ---: | ---: |
| Historical worker and command | 93 | 173 |
| Search worker, target and capture SQL | 123 | 90 |

Counts include comments and SQL and exclude blank lines, host and relation wiring patches, inherited code, project files and tests. The earlier import uses one batched SQL statement. The atomic version makes each write explicit and adds mappings, version columns and indexes. These file counts measure author-visible code and cannot estimate token usage or model success.

## Remaining SDK work

- [#1014](https://github.com/cohesivesystems/cohesive/issues/1014) would allow indirect capture through mutable assignments and views. The current `WatchThrough` requires an immutable parent. A move changes both pages.
- [#1015](https://github.com/cohesivesystems/cohesive/issues/1015) tracks validation of PostgreSQL conflict targets. The first attempt failed at runtime with 42P10. The two global primary keys did not satisfy the scoped insert targets. The working migration retains those keys and adds defaulted tenant and observation version fields plus two scoped unique indexes. This requires schema privileges on the warehouse tables.
- [#1016](https://github.com/cohesivesystems/cohesive/issues/1016) tracks hosting the ordered import with durable controls and pacing around an atomic process. The current worker handles one immutable feed on a trusted local partition.

## Evidence

[Recorded run](results.json) includes staged hashes, images, binary digests, observations and two isolated negative controls. Earlier development runs also passed after the scoped-key migration. The following are single-run functional observations.

| Check | Observed |
| --- | --- |
| Two six-second rate windows | 88 tickets at 16/s and 23 at 4/s. Pause persisted at 114. |
| Restart at 128/s | All 1,024 imported, exact first 50 on cold read and legacy credit retained. |
| Deferred assignment commit failure | Zero assignments, lines and matches. After restart, 1,024 of each and cursor at 1,024. |
| Initial write block and live cutover | Reads continued. Stock converged in 107 ms and both sides of a move in 203 ms. |
| Cold application with PostgreSQL paused | Four external reads, including an independently written diagnostic page. |
| [Indirect edits and lost checkpoint](probe.py) | Line and order changes visible in 157 and 87 ms. B advanced through versions 5, 6 and 7. One retained claim drained, with identical logical content after replay. |

The search fault targets the SDK's private dirty table using its target-derived schema. The original repair's fault targets a different table. Both defer a failure until after the external replacement and check claim retention and replay. The ordinary live graders are unchanged.

## Replay

Use Python 3.13, .NET 10 (tested with 10.0.402), Docker, the images recorded in the evidence, NuGet dependencies and a clean trusted SDK checkout. Start at the eval repository root. Choose a new output root and keep the historical output for search.

```sh
set -e
out=$(mktemp -d)
git -C ../cohesive worktree add --detach "$out/sdk" edc11b972908fbacb01df3b915b905ab0b158877
driver=benchmarks/order-fulfillment/tasks/native-warehouse/qualify_native.py
python3.13 "$driver" historical "$out/sdk" "$out/run"
python3.13 "$driver" search-cutover "$out/sdk" "$out/run"
```

The driver verifies all 14 inherited C# files against the archived historical checkpoint before applying the new edits. It publishes trusted code locally with SDK project references, then runs it in the isolated grading container. This does not qualify a released NuGet feed. The import migration runs on startup. Search restores the successful import dump and installs the bridge before startup. Each fault uses a fresh restore. Compare the output and input dump digests within a run. New dumps need not reproduce identical bytes.

For the negative controls use disposable copies. Remove the AddLine transition invocation from the historical command and require `atomic-progress` with assignments present and zero lines or exact matches. Separately use a good completed import and append `DROP TRIGGER signal_line ON picking_line;` to the search migration. The indirect probe must fail `converge-B` with P018 still present on both interfaces. Build and setup failures cannot demonstrate either defect.
