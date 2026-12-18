# Warehouse pause with a developer guide

**Three of four independent submissions passed all 28 checks, up from zero in [#369](../second-site/README.md).** All four edited production code and initialized a new site at startup. All four still wrote their own SQL for that step.

The [guide](DEVELOPMENT.md) describes what can run offline, which service owns persistence, how schema preparation differs from host startup and what PostgreSQL locks during an atomic Process. The [pinned protocol](protocol.md) changed only this file and its fingerprint inside the export. We reused the prior qualified reference and controls, then graded fresh submissions in new fixtures.

[Assignment](pins.json) · [First grades](results.json) · [Comparison](comparison.json) · [Trace review](observations.json) · [Separate checks](postrun.json) · [Reproduction](REPRODUCE.md)

## Behavior and effort

| Slot and frozen patch | #369 common checks | New common checks | New second site | First edit charge, old → new | Total charge, old → new |
|---|---:|---:|---|---:|---:|
| [1 source](submissions/1-source.patch) | Build failed | 27/27 | Passed | 59,424 → 31,675 | 63,417 → 63,428 |
| [1 CLI](submissions/1-cli.patch) | 14/27 | 27/27 | Passed | No edit → 35,702 | 62,073 → 60,109 |
| [2 CLI](submissions/2-cli.patch) | 14/27 | 27/27 | Passed | No edit → 30,255 | 60,858 → 64,189 |
| [2 source](submissions/2-source.patch) | 14/27 | Setup failed | Blocked | No edit → 26,987 | 60,150 → 61,439 |

In #369 three unchanged trees stopped at the first warehouse's missing endpoint. Here three authors passed pause and resume at a new site before its first reservation, including isolation from an already paused site. The fourth failed during registration. That blocked the other 26 common schedules and the additional site probe. Its behavior remains unknown.

All eight turns printed the full guide for their respective starter before editing or stopping. The first new production edit came at a median of 30,965 charged tokens. Only one earlier turn made an edit. Each reading is the last usage event before a recorded write, so it can lag the actual work.

| Across four turns | #369 | With guide |
|---|---:|---:|
| Uncached input | 225,295 | 213,397 |
| Output | 21,203 | 35,768 |
| Charged | 246,498 | 249,165 |
| Completed shell commands | 85 | 94 |
| Recorded shell bytes before first edit or stop | 925,715 | 534,944 |
| All recorded shell bytes | 927,743 | 1,331,746 |
| Missing command outputs | 1 | 2 |

Recorded shell output before editing or stopping fell 42%. This measure includes the whole turn for the three earlier non-editors. After editing, a single search in 2 CLI printed a 533,211-character generated document line. Shell bytes are a volume measure and cannot be converted directly to billed tokens. Every turn reached the same 60,000 uncached input plus output cap. The meter stops on the first crossing. This comparison cannot establish savings in the cost of finishing.

## What the authors implemented

Each submission added a mapped policy, an atomic Process and service bindings, used `PointRead` to synchronize on an existing row, and placed a per-site `INSERT … ON CONFLICT DO NOTHING` outside schema preparation. None used `AddPostgresPartition` or `InitializePartitionAsync`. Neither symbol appeared in captured command output. Both CLI-equipped authors used offline documentation and development export without an observed Cohesive CLI invocation.

All four exports reported `services.subjectSuccessConflict` at least once. The starter returns 202 for existing commands. The new controls need 204. One outcome type had been used for both success responses. The three passing submissions separated them.

| Slot | Observed verification |
|---|---|
| 1 source | Fixed an optional flag and the outcome mapping. Export passed at command 27. Existing offline tests passed at 28. |
| 1 CLI | Last observed export failed at 17. The frozen tree contains the separate mapping. A maintainer export passed on an isolated copy. The trace lacks a completed event for that last fix. |
| 2 CLI | Corrected the mapping after command 10. Export passed at 12 and offline tests at 14. Added an HTTP suite and syntax-checked it. No live execution of that suite was observed. |
| 2 source | Worked through optional flag errors. The registration conflict at command 23 remained in the frozen tree and reproduced independently. |

Only 2 CLI added a test file. Nobody submitted the requested handoff. Passing the independent checks addresses behavior and leaves these deliverables separate. All four changed six production files, across 23–27 edit hunks. [Per-file counts](comparison.json) exclude the generated snapshots.

The same model, task, SDK, order and budget make this a useful development comparison. Four sessions on a single request cannot establish causality or distinguish the contributions of the guide's sections.
