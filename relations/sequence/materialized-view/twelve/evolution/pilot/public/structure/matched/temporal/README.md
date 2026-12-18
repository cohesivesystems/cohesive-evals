# Stage 19 · Effective-dated dispatch names

When a dispatcher corrects a name at time 150 and the next version starts
at 200, a visit at 150 must change and one at 200 must stay untouched.
If the correction moves to 175, the visits that lose the old name also
need a refresh. The [requirement](requirement.md) defines both images using
the current committed timeline, including late and repeated notifications.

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
