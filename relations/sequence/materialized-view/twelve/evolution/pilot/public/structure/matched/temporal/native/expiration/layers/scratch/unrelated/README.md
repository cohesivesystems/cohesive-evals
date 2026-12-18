# Stage 22 · Building verification after the shared preview fix

**All 16 reviewers independently built checks that reproduced every expected
observation.** Five of eight Cohesive reviewers ran the same change list
against both versions without special cases. All five checks failed on
the earlier SDK when replayed unchanged.

| Eight fresh GPT-6.2 Sol sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Exact clean replays | 8/8 | 8/8 |
| Exact final answers | 8/8 | 8/8 |
| Exact owner sets across both versions | 160/160 | 160/160 |
| Exact displayed names across both versions | 288/288 | 288/288 |
| Correct on first verification command | 1/8 | 0/8 |
| Nonzero verification commands / total | 7/15 | 8/16 |
| Median seconds to first exact output | 49.6 | 37.8 |
| Median nonblank lines in saved checks | 108 | 73 |
| Uncached input | 108,945 | 89,753 |
| Output | 16,784 | 12,583 |
| Total charged tokens | 125,729 | 102,336 |
| Median charged tokens | 15,923 | 13,013 |

Cohesive used 18.6% fewer charged tokens in aggregate. Its checks were
shorter and reached exact output sooner with fewer tokens in each pair.
Time includes reading, coding, builds and execution from the start of the
turn through the first successful command with the exact output. Token
counts include all uncached input and output through the final answer.
Lines include nonblank C# and shell source, including embedded SQL.

## What the change enabled

All eight Cohesive reviewers used PreviewAsync and AffectedRoots. Stage 21
has no UnitName or MarketName tables. Stage 22 uses them. With the new
[SDK](https://github.com/cohesivesystems/cohesive/commit/f71a2e51a5c7deecc9cbdca94edc4d40fcedb9e9),
a shared preview can accept the same change on both plans and return an
empty owner set for the unrelated plan. Missing required samples still
fail at preview construction. Strict mode still rejects unrelated events.

* Five checks, including [application 3](checks/Run-Cohesive-3-1/Program.cs),
  dispatched all 10 events to each version. In a separate
  [replay with the original SDK](prior_sdk.json), these five threw
  the missing UnitName exception. The [other three](checks/Run-Cohesive-2-1/Program.cs)
  skipped the seven unrelated events for stage 21 and passed on both SDKs.
* All eight [conventional checks](checks/Run-Conventional-2-1/Program.cs)
  seeded PostgreSQL, ran backfills, read documents and installed triggers
  to observe document writes after ApplyAsync. They skipped the seven
  events absent from stage 21. As in the previous cohort, the specified
  empty sets count toward correctness. These checks and the three
  conditional Cohesive checks executed 49 of the 56 observations.
  Write tracking depends on refreshes causing writes. Offline preview
  does not verify persistence.

In the [original study](../README.md) seven of eight Cohesive reviewers
encountered the missing-table exception. None did here. Every nonzero
verification command in this repeat came from relying on unavailable
Python in the .NET image. All 15 affected reviewers recovered on their
second command. No extra author sessions or feedback were provided.

## Matched observations

Each cell lists conventional C# first and Cohesive second.

| Block | Application-repeat | Charged tokens | Lines | Seconds |
|---|---|---:|---:|---:|
| 1 | 2-1 | 16,845 / 13,020 | 117 / 74 | 49.2 / 37.4 |
| 2 | 3-1 | 16,548 / 12,393 | 113 / 76 | 50.0 / 37.3 |
| 3 | 1-1 | 15,960 / 13,233 | 115 / 82 | 51.3 / 40.9 |
| 4 | 4-1 | 14,076 / 13,006 | 101 / 64 | 41.4 / 37.3 |
| 5 | 2-2 | 15,024 / 12,970 | 108 / 79 | 48.4 / 39.6 |
| 6 | 1-2 | 14,702 / 13,106 | 108 / 72 | 52.6 / 40.4 |
| 7 | 4-2 | 15,886 / 10,751 | 97 / 66 | 53.1 / 38.2 |
| 8 | 3-2 | 16,688 / 13,857 | 80 / 64 | 45.8 / 37.2 |

Four application pairs were each used twice on one model. The token gap
was 13.5% in the earlier cohort. This repeat also includes compiled AsOf
inspection in the new assembly. Neither the difference in effort between
cohorts nor the wall times isolate the effect of the SDK fix. The replay
of identical source on the two SDKs is the direct evidence about behavior.

## Reproduction and evidence

The [protocol](protocol.md) and [manifest](manifest.json) preserve the
earlier prompts, guide, applications, dependencies and limits except for
the Relations assembly and its XML documentation. Eight distinct stack
and application combinations built both versions during qualification.
See [individual answers and grades](reviews.json), [summary](summary.json)
and [reviewer source](checks/).

The original replay invocation in the sealed rerun.py passed schedule
entries without packet hashes. It stopped before executing any checks.
Keep that file unchanged for provenance. Use [replay.py](replay.py)
with the same five path arguments after authoring. It validates the
manifest and supplies the complete records to the original grader.
Then use rerun.py collect and check_repeat.py. The separate prior_sdk.py
diagnostic takes the run directory and original feed. Transcripts and
raw command output remain local.

## Earlier failing drafts

We recovered the two literal files in each first failing command for the
seven earlier reviewers who encountered an unregistered UnitName.
[Receipts](diagnostic.json) identify those drafts by hash. The drafts
and original transcripts stay local.

All seven failed on UnitName using 3f03936a. With f71a2e51 all seven ran
both supplied applications and reached their Python formatting step,
which failed because the offline image has no python3. Neither version
passed the full entry point on these drafts.

In a separate diagnostic we replaced only the Python formatter with
tail commands reading the last line from each version's output file.
The unchanged C# programs returned all 56 expected observations in each
of seven checks, including empty owner sets for unrelated inputs.
These are selected prior failures and do not measure fresh reviewer effort.
