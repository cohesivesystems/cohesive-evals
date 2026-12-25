# Stage 24 · Automatic capability context

**All eight authors given the capability index through AGENTS.md used
IncrementalGroups. Seven of eight used it with the project comment alone.**
The automatic arm used 43.2% more charged tokens than the comment-only
arm. Seven matched pairs used the API in both conditions. The remaining
pair accounts for the entire adoption difference.

[Protocol](protocol.md) · [Exact project instructions](../../index.md) · [Sealed inputs](manifest.json) · [Delivery receipts](delivery.json) · [Discovery flags](adoption.json) · [Submissions and scores](results/results.json) · [Matched groups](summary.json) · [Measurements](measurements.json)

## What changed

The [overview experiment](../README.md) found that no session returned
the README content markers. Here the two Cohesive groups started with
the same project comment and no README. One also received the 625-byte
index verbatim as AGENTS.md. It lists eight capabilities without an
instruction to use any of them. The conventional packets, task prompts,
starter code, SDK binaries, guide, verification prompts and grader were
unchanged. Automatic context deliberately changes what the model sees
outside the task prompt.

The controller normally disables project documents. A per-thread
override allowed up to 1,024 bytes for the automatic arm. All eight
treatment threads reported only `/work/AGENTS.md` as a loaded source.
All 16 control threads reported no instruction sources. The controller
checked those paths and the staged bytes before the first turn.

| Discovery evidence | Comment only | Comment + AGENTS.md |
|---|---:|---:|
| Automatic delivery | 0/8 | 8/8 |
| Project entry returned before first edit | 8/8 | 8/8 |
| Guide example and type XML returned before edit | 7/8 | 8/8 |
| API present in draft and final | 7/8 | 8/8 |

All 16 Cohesive sessions also retrieved the project entry before editing,
so this comparison cannot establish whether automatic context helps
authors who skip the project file. Delivery and command output do not
prove attention. The only [hand-written Cohesive solution](results/Cohesive-1-1-final.cs)
used 96 lines. Its [matched automatic-context solution](results/Agents-1-1-final.cs)
used 22. Across the other seven pairs the automatic arm added six
more lines in total. With four parents used twice, the one discordant
pair is weak evidence for a general adoption benefit.

## Measured outcomes

We ran 24 fresh GPT-6.2 Sol sessions in eight concurrent triples,
one build-only and one executable verification session per parent
in each condition. All 12 executable sessions recorded a successful
scratch run. No attempt was replaced. No production code changed
after the first draft.

| Eight sessions each | Conventional C# | Comment only | Comment + AGENTS.md |
|---|---:|---:|---:|
| Drafts passing all 95 checks and reopening | 8/8 | 8/8 | 8/8 |
| Finals passing all 95 checks and reopening | 8/8 | 8/8 | 8/8 |
| Median allocation per 256 updates and snapshots | 247 KiB | 214 KiB | 214 KiB |
| Methods added | 43 | 28 | 24 |
| Existing methods edited or removed | 0 | 0 | 0 |
| Draft charged tokens | 90,081 | 68,363 | 104,554 |
| Verification charged tokens | 34,113 | 20,496 | 22,736 |
| Total charged tokens | 124,194 | 88,859 | 127,290 |
| Median per session | 15,472 | 10,374 | 14,703 |
| Production lines added | 734 | 263 | 195 |
| Production lines removed | 0 | 0 | 0 |

Relative to conventional C#, automatic context used 2.5% more charged
tokens in total and added 73.4% fewer production lines. The automatic
arm used fewer tokens than its conventional match in five of eight
groups. Its higher total reflects the size of the differences in the
remaining groups. The SDK implementation is excluded from application
line counts.

## Why the token totals differed

This [first-request breakdown](initial_usage.json) is a post hoc
diagnostic. Charged tokens are uncached input plus output. The
original budget and all recorded charges remain intact.

| Charged component | Conventional C# | Comment only | Comment + AGENTS.md |
|---|---:|---:|---:|
| First request uncached input | 2,312 | 1,408 | 29,304 |
| Subsequent uncached input | 103,048 | 74,020 | 86,177 |
| All output | 18,834 | 13,431 | 11,809 |

The automatic arm started with 16,975 input tokens per session versus
16,816 for the comment-only arm. All comment-only sessions reported
16,640 cached tokens on the first request. Four automatic sessions
reported 16,640 and four reported 9,984. That yields 1,272 additional
input tokens and 26,624 fewer cached tokens across eight first requests.
The resulting 27,896 additional uncached tokens account for 72.6% of
the 38,431-token difference. Subsequent uncached input added 12,157,
while output fell by 1,622. The counters establish the arithmetic.
They do not identify why cache reuse varied or whether the pattern
will recur.

## Matched sessions

Each cell shows charged tokens and production lines added. A star
indicates SDK aggregation.

| Parent / repeat | Verification | Conventional C# | Comment only | Comment + AGENTS.md |
|---|---|---:|---:|---:|
| 2 / 1 | Executable | 13,416 / 91 | 13,219 / 26 ★ | 22,590 / 26 ★ |
| 3 / 1 | Build | 18,507 / 78 | 9,720 / 21 ★ | 15,863 / 26 ★ |
| 1 / 1 | Executable | 13,676 / 103 | 10,451 / 96 | 19,811 / 22 ★ |
| 4 / 1 | Build | 15,774 / 82 | 10,297 / 21 ★ | 11,080 / 26 ★ |
| 2 / 2 | Build | 17,370 / 103 | 8,434 / 26 ★ | 19,358 / 26 ★ |
| 1 / 2 | Build | 14,216 / 96 | 9,813 / 22 ★ | 12,130 / 22 ★ |
| 4 / 2 | Executable | 16,065 / 93 | 12,387 / 25 ★ | 12,915 / 21 ★ |
| 3 / 2 | Executable | 15,170 / 88 | 14,538 / 26 ★ | 13,543 / 26 ★ |

## Scope and interpretation

Source review confirmed all 15 SDK users delegated replacement and
snapshot projection and declared distinct unit, distinct type and
missing-name counts. The other nine maintained the counts locally.
No implementation scanned the entire fleet on a change. All SDK
finals allocated 214 KiB each for the measured consumer loop.
The hand-written finals used 116–304 KiB. Publication and seeding
were outside the measurement. No escaped defect was observed.

For this task the project comment alone had the lowest total charged
cost and seven correct SDK implementations. To measure the standalone
effect of automatic context, compare all four combinations of project
comment present or absent and AGENTS.md present or absent while tracking
first-request cache reuse separately.

## Reproduction

Prepend this directory and its overview parent to the earlier project
index study module paths. Use the original index run as previous and
the same native counts feed. Run context_study.py prepare in a new
output directory, compare the packet manifest to the seal and run
validate. Use probe to check all three thread configurations without
starting a turn. The controller digest identifies the calibration
module used for these sessions.

For a separately authorized run use live, grade and export. Copy the
exported results directory here. Run context_results.py against the
run directory and check_context.py here. The draft and final tool
indicators describe implementation and verification respectively.
The index heading flag reflects command output and is separate from
the thread-start receipt. Raw transcripts and packet copies stay local.
