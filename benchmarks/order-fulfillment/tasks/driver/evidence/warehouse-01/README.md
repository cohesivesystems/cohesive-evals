# Carrying ranked picking through three warehouse requests

**All nine frozen applications passed the independent product checks.** The conventional author finished all three tasks with the lowest token charges. The MCP author hit the budget twice. Both unfinished trees still built and passed. No maintainer application repairs entered the next task.

| Growth tokens charged | Conventional | Cohesive | Cohesive + MCP |
|---|---:|---:|---:|
| [Import while picking](../../../historical/task.md) | [21,455](historical/conventional/session/) | [27,984](historical/cohesive/session/) | [43,529](historical/cohesive-mcp/session/) |
| [Publish to Elasticsearch](../../../search-cutover/task.md) | [35,428](search-cutover/conventional/session/) | [49,520](search-cutover/cohesive/session/) | [60,374](search-cutover/cohesive-mcp/session/)¹ |
| [Review reservation moves](../../../reassignment/task.md) | [26,094](reassignment/conventional/session/) | [38,160](reassignment/cohesive/session/) | [60,146](reassignment/cohesive-mcp/session/)¹ |
| Total | **82,977** | **115,664** | **164,049** |

¹ The controller interrupts at the first usage update reaching 60,000. These charges include the final response increment. All other turns ended normally. Model capacity delayed the conventional import by about 11 minutes, inside the 45-minute limit. Avoid comparing wall times.

**Where the extra tokens went.** Positive input growth accounts for 45,088 of the 48,385 extra tokens in the MCP trajectory relative to code-only. Output accounts for 3,297. The MCP author made 91 shell calls and 10 MCP calls, compared with 62 shell calls for code-only and 44 for conventional. Input growth includes shell output and context changes. It cannot all be attributed to MCP responses.

Each arm carried its own source and verified stores. Conventional and Cohesive started from [#169](../growth-09/README.md), MCP from [#181](../growth-17/README.md). We rechecked all three ranked applications on SDK `bfed4d41`. With different starting queries, an exporter defect and one trajectory per arm, these results cannot isolate a framework or MCP effect.

## What each arm built

| Decision | Conventional | Cohesive | Cohesive + MCP |
|---|---|---|---|
| Commit one historical ticket | [PostgreSQL job row and locked batch](historical/conventional/session/submission.patch) | [SQL worker with a due-time check](historical/cohesive/session/submission.patch) | [Stored ordinal and rate](historical/cohesive-mcp/session/submission.patch) |
| Find and publish changed pages | [Compare SHA-256 fingerprints in PostgreSQL](search-cutover/conventional/session/submission.patch) | [Compare the SQL view to Elasticsearch and bulk write differences](search-cutover/cohesive/session/submission.patch) | [Run the typed pick-list query in a snapshot, persist pending JSON pages and acknowledge each write](search-cutover/cohesive-mcp/session/submission.patch) |
| Deduplicate reviews | [Unique move ID](reassignment/conventional/session/submission.patch) | [Mark moves reviewed and insert by event ID](reassignment/cohesive/session/submission.patch) | [Join the event log to unique review IDs](reassignment/cohesive-mcp/session/submission.patch) |

All three use row locks for import, periodic reconciliation for search and a PostgreSQL trigger for review events. A reversal followed by the same move creates a new event. Redelivery keeps the original review identity. The task specified a serial writer, so these checks establish no ordering guarantee for concurrent writers.

The MCP arm reused the typed relation for both live and published reads. Each author still wrote the publication worker. Selective writes kept the unrelated document stable. The cost of recomputing every location remains unmeasured.

## MCP controls

The original MCP search author added the official client. The application built, but the separate semantic exporter failed three times with NU1004. The author removed the package and switched to HTTP, after which refresh succeeded. The previous exporter also omitted the SDK packages required by lookup. Neither original search nor reassignment author called lookup. [Control details](REPRODUCE.md#mcp-controls).

We repeated each task with the corrected exporter on its original checkpoint. The [repeat search author](search-cutover/cohesive-mcp/refresh-repeat/submission.patch) retained the official client and finished at 55,449. The [cutover task passed](search-cutover/cohesive-mcp/refresh-repeat/task-only.json), but the [version handoff failed](search-cutover/cohesive-mcp/refresh-repeat/restart.json). The publisher keeps previous values in memory, so regaining ownership republishes all pages. Two seconds after restart, A/B/H advanced from 3/4/2 to 4/5/3 with identical contents. All three original applications preserved 2/3/1. This extra observation shows how a valid choice today can create work at the next request.

| MCP task | Original | Corrected exporter | Product checks | Additional version handoff |
|---|---:|---:|---|---|
| Cutover | 60,374 · stopped | [55,449 · completed](search-cutover/cohesive-mcp/refresh-repeat/) | Both passed | Original passed, repeat failed |
| Reassignment | 60,146 · stopped | [48,454 · completed](reassignment/cohesive-mcp/refresh-repeat/) | Both passed | Both preserved the unrelated page |

The [reassignment repeat](reassignment/cohesive-mcp/refresh-repeat/submission.patch) began on the original qualified two-store checkpoint. It retained the official client, completed seven semantic calls and passed independent pause, recovery and replay checks. Neither repeat encountered the exporter lock failure. The cutover repeat made one invalid document inspection and recovered. These are fresh sessions, so the token differences cannot be attributed solely to the exporter.

## Evidence

- Each unchanged starter failed its named negative control. Each submission was frozen before grading and rebuilt from its patch. The next author inherited the independent grader's restored stores.
- All imports completed 1,024 tickets. A separate deferred commit failure left zero assignments and lines, then all 1,024 after restart. Retained checks covered 310 cancellation observations, 15 ranked page checks and seven exclusion checks per arm.
- Search checks included blocked writes, direct PostgreSQL changes during backfill, a cold restart and a diagnostic page served with PostgreSQL paused. The external store recorded four additional reads per arm during the outage check.
- Each reassignment run exercised the two independent pauses, three restart boundaries and repeated review replay. The unrelated history page remained at version 1. The retained lifecycle check compared 3,452 observations on every original submission, including 64 seeded sequences.

[Protocol](protocol.json) · [Checked report](report.json) · [Reproduce](REPRODUCE.md)
