# Stage 19 · Effective-dated dispatch names

When a dispatcher corrects a name at time 150 and the next version starts
at 200, a visit at 150 must change and one at 200 must stay untouched.
If the correction moves to 175, the visits that lose the old name also
need a refresh. The [requirement](requirement.md) defines both images using
the current committed timeline, including late and repeated notifications.

## Stage 19 results on SDK 0447e4c8

**The temporal change cost more to implement on Cohesive in this baseline.**
Across eight matched sessions per stack, Cohesive used 300,711 charged tokens
versus 191,552 (+57.0%) and changed 885 application lines versus 397 (2.23×).
Cohesive used more tokens in seven pairs and changed more lines in all eight.
The difference was already present before review. Drafting used 216,622 versus
128,552 tokens and changed 874 versus 355 lines.

| Stack and review | Draft tokens | Review tokens | Total charged | Draft lines changed | Final lines changed |
|---|---:|---:|---:|---:|---:|
| Conventional build | 64,406 | 11,523 | 75,929 | 180 | 180 |
| Conventional executable | 64,146 | 51,477 | 115,623 | 175 | 217 |
| Cohesive build | 110,647 | 15,796 | 126,443 | 439 | 441 |
| Cohesive executable | 105,975 | 68,293 | 174,268 | 435 | 444 |

Tokens count uncached input plus output. Changed lines sum additions and
deletions relative to each starter. Both stacks changed 64 regions across
their final applications. Median added, edited or removed member signatures
were 4.5 for conventional and 5 for Cohesive, counting a signature change
as a removal and addition. The temporal edit was larger on Cohesive, though
the entire final Search.cs remained smaller at 199–213 source lines versus
489–518. The counts exclude the SDK, supplied contracts and offline probes.

### Correctness and the observer gap

| Stack | Frozen draft grades | Frozen final grades | Separate diagnostic replay |
|---|---|---|---|
| Conventional C# | 8 unsupported | 8 unsupported | All 16 checkpoints covered by 12 distinct passing sources |
| Cohesive | 8 passed | 8 passed | No blocked checkpoints |

The frozen observer recognized paired text arrays but rejected the
conventional reverse queries pairing label IDs with bigint timestamps.
All 32 checkpoints reached EV-19-2. The 16 conventional checkpoints stopped
there on unsupported instrumentation, leaving EV-19-3 through EV-19-7 and
cold readback ungraded. No named behavioral failure, setup failure, build
failure or unrelated runtime failure was observed. A comparative escape
rate cannot be calculated from the frozen grades.

The [separate replay](replay.json) ran each distinct blocked source once and
linked identical drafts and finals by SHA-256. All 12 passed all 65 checks
and cold readback. With this additional evidence there were no observed
escapes, draft-to-final behavioral repairs or regressions. The original
grades remain unchanged. Costs count only the 16 author sessions.

The [observer extension](replay_time.py) accepts one or two label/time pairs
of equal length and checks the cursor, ordering and bound parameter. It
records the actual page limit for the inherited size assertion. The observer
also has a limitation in the other direction. Cohesive authors used WITH
queries that bypass its SELECT-only reverse-query parser. Inspection of all
eight finals found explicit keyset cursors and bound page sizes. The grader
independently checked hydrated owners and committed writes, but SQL coverage
was asymmetric. A future comparison should qualify both query forms first.

### Matched submissions

Each cell gives charged tokens and changed lines in the final application.
[Session records](results/results.json) include checkpoint hashes, grade
classifications, phase usage and application changes.

| Starter | Review | Conventional C# | Cohesive |
|---|---|---:|---:|
| 1 | Build | 12,228 / 47 | 32,608 / 123 |
| 1 | Executable | 28,923 / 55 | 41,769 / 113 |
| 2 | Build | 21,503 / 44 | 24,775 / 103 |
| 2 | Executable | 22,285 / 51 | 35,617 / 103 |
| 3 | Build | 22,612 / 46 | 39,318 / 107 |
| 3 | Executable | 36,969 / 44 | 36,191 / 116 |
| 4 | Build | 19,586 / 43 | 29,742 / 108 |
| 4 | Executable | 27,446 / 67 | 60,691 / 112 |

All drafts were sealed before review. Fifteen sessions completed normally.
[Cohesive 4 executable](results/Cohesive-4-2-final.cs) reached the token
limit during review. The controller recorded 691 tokens beyond the cutoff
at the first crossing. We graded the submitted file and included full usage.
Excluding that entire pair as a sensitivity check leaves a 46.3% token gap.

### What changed relative to stage 18

The [exact-edition task](../editions/README.md) fits a composite lookup.
Here all eight Cohesive authors wrote a PostgreSQL view for historical
selection, their own SQL to find owners in affected time intervals, and
an explicit transaction with batched root updates. Conventional authors
could extend the existing SQL reader and reverse paging loop. Compare
[conventional starter 1](results/Conventional-1-1-final.cs) and
[Cohesive starter 1](results/Cohesive-1-1-final.cs). Both approaches relied
on application SQL for the two temporal rules.

All eight executable reviewers ran successful offline checks. The four
Cohesive reviewers previewed plans with supplied winners. The four
conventional reviewers used reflection to exercise application logic,
including a local PostgreSQL stand-in on starter 3. None of those previews
or stand-ins establishes that PostgreSQL selected the correct interval.
Command review found no draft execution or application tests in build-only
review. Four authors per stack edited their applications after sealing.
On conventional C# all four were in executable review. On Cohesive two
were in each condition.

The result suggests testing a native as-of relationship that derives both
the winner and the affected intervals and can be previewed from raw history.
These four starter pairs cover a single requirement. They do not establish
a general ranking of the stacks.

## Local qualification

Both [reference implementations](temporal_refs.py) passed all 65 checks and
cold readback. All eight unchanged stage 18 applications passed the inherited
58 checks before failing EV-19-1. The [scorer](Timeline.cs.txt) specifies
the expected results and owner sets directly.

| Check | New behavior |
|---|---|
| EV-19-1 | Inclusive start, exclusive successor, empty winning name, absent keys, null times and 120 unrelated future versions |
| EV-19-2 | Retroactive insert across two owner pages, injected failure on the second page, rollback, retry and duplicate delivery |
| EV-19-3 | Shifted start, overlapping old and new intervals and a delayed insertion notice |
| EV-19-4 | Cross-label transfer and deletion with fallback |
| EV-19-5 | Deleting a successor extends its predecessor and a masked edition still triggers refresh |
| EV-19-6 | Stop transfer, retargeting, timestamp edit and no remaining owner |
| EV-19-7 | New correction after transfer, unused interval, full rebuild and persistent readback |

The [four negative controls](faults.json) rejected a strict start comparison,
an unbounded end that also refreshed B, a reschedule that missed C and D,
and a skipped deletion that left C stale.

## Reference change scope

| First starter pair | Added | Deleted | Changed regions |
|---|---:|---:|---:|
| Conventional C# | 26 | 6 | 8 |
| Cohesive | 59 | 5 | 7 |

Both references use an indexed PostgreSQL lookup for the most recent qualifying
name. Conventional C# adds it to the existing stop query and reuses its owner
paging loop. On the unchanged SDK, the Cohesive reference exposes the winner
through a SQL view keyed by stop ID. It selects affected owners explicitly and
batches root refreshes within a single transaction. The typed relation alone
does not contain the timeline logic. A sample preview supplied with already
resolved names would therefore miss errors in temporal selection.

These are reference diffs only. The [protocol](protocol.md) compares first
drafts and final applications on four matched pairs under both review conditions.
The [manifest](manifest.json) binds each input, controller, scorer and fixture.
An initial scorer variable collision was fixed before qualification. The first
Cohesive reference also failed an inherited unrelated-event check. It now
delegates other events through IMaterializedView to preserve that filtering.

## Local reproduction

Use the previous stage's Python paths with temporal and editions first.
PREVIOUS contains the sealed stage 18 packets and FEED is unchanged. Use
a fresh RUN directory.

```sh
python3.13 check_time.py
python3.13 temporal.py references "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 temporal.py controls "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 time_faults.py "$FEED" "$MATRIX" "$RUN"
cmp "$RUN/faults.json" faults.json
python3.13 time_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 time_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

For authorized sessions use the validate arguments with live, grade and export
in order. Build the existing quality profiler before export. Keep raw logs local.

Run replay_time.py with the same six path arguments after grading, without
an action argument, to reproduce the diagnostic on a fresh replay directory.
Compare RUN/diagnostic/replay.json against replay.json. The eight standalone
[observer checks](ObserverChecks.cs.txt) use the conventional project as an
executable with the extended Probe.cs and the checks as Program.cs. They cover
valid arrays, mismatched lengths, excess images, oversized bound reporting,
a different sort key, a literal limit and an inclusive cursor.
