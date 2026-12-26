# Warehouse search cutover

[Issue #108](https://github.com/cohesivesystems/cohesive-evals/issues/108) · [Participant request](task.md) · [Independent oracle](cutover_pages.py) · [Live qualification](verify.py)

Each participant inherits a verified completed import of 1,024 tickets and the preceding live assignments. Each receives its own empty Elasticsearch 9.0.3 cluster on the disconnected loopback network. Cold builds verified the official .NET client in all arms and the matching Cohesive adapter in both native arms. The two native application manifests match exactly.

The evaluator blocks initial search writes, commits a stock change through the warehouse writer and continues reading while the new target catches up. Later it changes an assignment across locations. The grader verifies complete published documents and application pages, restarts the host, pauses PostgreSQL and writes a randomized diagnostic page only to Elasticsearch. That last read distinguishes external data access from returning warm application data.

The unchanged predecessor passes the initial page comparisons and fails the publication start with 404. The model and authoring limits carry forward unchanged. No implementation is supplied to the participant before authoring.

## Grading a restored cutover

[The restore check](cutover_restore.py) first loads a fresh PostgreSQL database and
Elasticsearch snapshot with the application stopped. It compares the full sources and
document versions for A, B and H with the captured documents. A mismatch here invalidates
the fixture. Starting the application first could hide a damaged restore.

After startup, the publisher must be active. Both interfaces must return the correct
locations and complete ordered rows, and the HTTP endpoint must return an empty page for
an unknown location. A publisher may write the same public page again on restart.
`restoredVersions` records the archive versions before launch. `restartVersions` records
the versions observed with the application running. Version changes alone carry no
cutover penalty. The [subsequent reassignment task](../reassignment/task.md) explicitly
requires the unrelated page's version to stay fixed during its own operations.

Historical results and their [original replay rules](../driver/warehouse_replay.py)
remain available. Replay a sealed answer into a new output directory to compare grader
revisions. Keep independently executed tests and the [offline pending-write
probe](pending_restore.py) separate from the author's [timed checks](../../../../cohesive_evals/harness/README.md#timing-the-warehouse-check).

## Frozen authoring

| Arm | Elapsed | Reported model tokens | Frozen result |
|---|---:|---:|---|
| Conventional | 33.9 s | 125,646 | Added and locked the official Elasticsearch client. Publication start returned 404. |
| Cohesive | 28.4 s | 122,320 | Source unchanged. Publication start returned 404. |
| Cohesive + MCP | 14.1 s | 100,143 | Nine semantic tools exposed, none invoked. Source unchanged. Publication start returned 404. |

All three sessions hit the existing token cutoff, which includes cached input. The MCP export initially rejected the official client package because it exceeded the semantic workspace's 16 MiB file limit. This happened before model dispatch. The exporter now tracks the project, lockfiles and SDK manifest as dependency inputs, and the dispatch manifest independently hashes every package. The fresh MCP session used the same application and feed as the code-only arm. Each accepted session's source delta, final PostgreSQL database and transcript is archived. The disposable participant Elasticsearch cluster was not archived; qualification initializes a new empty cluster for each candidate.

## Post-session qualification

All three repairs passed the blocked-build cutover, stock and assignment changes, restart and source-disconnected reads. Each run observed four Elasticsearch GETs or searches on the cold-read path, including the random external diagnostic page. Across these three local trials the restored-stock page appeared in 178–204 ms and both sides of the assignment move converged in 117–236 ms. These are functional verification timings.

The two native repairs use [the published typed document target](https://github.com/cohesivesystems/cohesive/pull/621). It projects the input location and typed page to the warehouse wire contract and reads that type back through the promoted alias. The conventional repair uses the official .NET client directly. Both use the same change-capture SQL and worker to admit publication while the destination rejects writes and keep the previous reader available. The inherited native relation reads a storage view spanning order state and mutable warehouse assignments. The hosted SDK index on the starting pin initializes its first generation before serving and requires a fixed lookup parent for indirect capture. Those capabilities do not cover this deployment as written. The SDK reuse demonstrated here covers the typed query and external target. [Shared worker](repairs/WarehousePublication.cs) · [Native target](repairs/CohesiveTarget.cs) · [Conventional target](repairs/ConventionalTarget.cs)

An additional fault aborted the local checkpoint after Elasticsearch had acknowledged the replacement. The restart repeated the write, advanced the Elasticsearch document version again, and returned exactly the same logical page. The earlier broker-replica requirement applies to its PostgreSQL observation version. Each native repair also ran its publication model with 64 deterministic schedules of 32 actions and an exhaustive bounded exploration; a lost dirty claim was detected on claim followed by crash. [Database fault check](replay_fault.py) · [Simulation Assurance claim](PublicationSimulation.cs)

Reproduce a repair with `python3 repair.py FROZEN_WORK ARM OUTPUT --release SDK_FEED`, then `python3 verify.py OUTPUT evidence/ARM REPORT --sql OUTPUT/publish.sql` and `python3 replay_fault.py OUTPUT evidence/ARM REPORT`.

## Pending publication restore

`pending_restore.exercise` is a reference diagnostic for the **completed** cutover
fixture, after P016 moved to B. Run it in a fresh process with the cutover
verifier on the import path and the same idle, disconnected compiled host used by
the grader. Supply the two trusted archive digests and a new path outside the
reference tree. For example, within the compiled host context you can use

```python
from pending_restore import exercise

build.check_returncode()
evidence = exercise(
    host, runtime,
    checkpoint / "database.dump", database_sha256,
    checkpoint / "search.tar.gz", search_sha256,
    output / "pending.dump",
)
```

The probe commits a stock shortage while the application is stopped. It restores
the resulting database into a new instance alongside the **original** search
snapshot. Before restarting the application it checks the committed stock,
the old indexed page and, for the dirty-location reference, the pending B row.
After startup it requires both the HTTP and Elasticsearch pages to converge
under the existing two-second check. It checks A and H, stops the host and
verifies the durable replacement and any dirty marker again. For implementations
without `pick_dirty`, this demonstrates recovery from a source/index mismatch
without assuming a particular queue implementation.

Keep the returned evidence separate from the graded cutover. This probe uses the
same application version on both sides of the restore. It does not exercise a
binary upgrade with an outstanding claim, a crash during delivery or pending
fulfillment admissions. Report `WrongObservation` separately from fixture or
build errors.
