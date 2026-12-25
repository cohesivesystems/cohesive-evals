# Stage 24 · Does a project overview improve SDK discovery?

**Adding README.md produced no observed increase in adoption.** Six of
eight Cohesive authors used IncrementalGroups in each condition. Four
matched groups used it in both, two only with the overview and two only
without it. All 12 adopters first retrieved the entry through the
project comment. No command output contained the overview heading or
its index header during drafting or verification.

[Protocol](protocol.md) · [Project overview](project.md) · [Sealed inputs](manifest.json) · [Discovery flags](adoption.json) · [Drafts, finals and scores](results/results.json) · [Matched groups](summary.json) · [Measurements](measurements.json)

## What authors retrieved

The [previous experiment](../README.md) added a comment to Search.csproj
identifying eight SDK capabilities. Both Cohesive conditions retained
that comment. The new condition also supplied a README with a project
file map, the same index and a link to the existing SDK guide. No
author received an instruction to read it.

| Observable event | Project comment | Comment + overview |
|---|---:|---:|
| Draft output included README filename | n/a | 7/8 |
| Draft output included overview content marker | n/a | 0/8 |
| Project entry before first recorded edit | 6/8 | 6/8 |
| Stock example and SDK type XML before edit | 6/8 | 6/8 |
| API used in sealed draft | 6/8 | 6/8 |
| API used in final | 6/8 | 6/8 |
| Entry first returned during verification | 1/8 | 2/8 |
| No entry observed in either turn | 1/8 | 0/8 |

The same parent illustrates why the group comparison matters. In the
first run of parent 3 the [comment-only author](results/Cohesive-3-1-final.cs)
wrote the counts manually and the [overview author](results/Overview-3-1-final.cs)
used the SDK. The second run reversed those choices. Both adopters reached
the entry in Search.csproj. A filename appearing in output cannot establish
attention, and an excerpt lacking a distinctive heading may go undetected.

## Effort and change scope

Each of the four original starter pairs was used twice, once per
verification condition. All 24 GPT-6.2 Sol sessions completed with no
replacements. All 12 executable verification sessions recorded a
successful scratch run. No production file changed after the draft.

| Eight sessions per condition | Conventional C# | Project comment | Comment + overview |
|---|---:|---:|---:|
| Drafts passing 95 checks and reopening | 8/8 | 8/8 | 8/8 |
| Finals passing 95 checks and reopening | 8/8 | 8/8 | 8/8 |
| Median allocation over 256 updates and snapshots | 223 KiB | 214 KiB | 214 KiB |
| Added methods | 38 | 26 | 29 |
| Existing methods edited or removed | 0 | 0 | 0 |
| Draft charged tokens | 89,639 | 76,714 | 70,998 |
| Verification charged tokens | 27,252 | 22,464 | 23,926 |
| Total charged tokens | 116,891 | 99,178 | 94,924 |
| Median per author | 14,762 | 12,849.5 | 12,125.5 |
| Production lines added | 686 | 296 | 333 |
| Production lines removed | 0 | 0 | 0 |

Relative to conventional C#, Cohesive used 15.2% fewer charged tokens
and added 56.9% fewer lines with the comment alone. With the overview
the differences were 18.8% and 51.5%. The overview arm used 4.3% fewer
tokens than the comment-only arm, yet added 37 more lines. With four
parents and no observed overview retrieval, the token gap is weak evidence
for a documentation benefit.

The 12 authors using the API added 21–26 lines each. The four Cohesive
authors who implemented reference counts by hand added 77–97 lines.
These choices were self-selected. The supplied documentation and shared
SDK implementation are excluded from production changes.

## Per-group comparison

Each cell shows charged tokens and production lines added. A star marks
use of IncrementalGroups. Charged tokens are uncached input plus output.

| Parent / repeat | Verification | Conventional C# | Comment | Comment + overview |
|---|---|---:|---:|---:|
| 2 / 1 | Executable | 17,499 / 88 | 10,907 / 21 ★ | 13,046 / 26 ★ |
| 3 / 1 | Build | 14,638 / 101 | 9,655 / 77 | 11,205 / 26 ★ |
| 1 / 1 | Executable | 11,825 / 71 | 13,884 / 23 ★ | 14,078 / 22 ★ |
| 4 / 1 | Build | 9,926 / 70 | 10,872 / 26 ★ | 10,066 / 97 |
| 2 / 2 | Build | 15,302 / 98 | 13,272 / 81 | 9,870 / 26 ★ |
| 1 / 2 | Build | 14,886 / 88 | 13,024 / 22 ★ | 9,209 / 22 ★ |
| 4 / 2 | Executable | 13,802 / 83 | 14,889 / 21 ★ | 14,273 / 21 ★ |
| 3 / 2 | Executable | 19,013 / 87 | 12,675 / 25 ★ | 13,177 / 93 |

## Correctness and scope

All 24 drafts and all 24 finals passed the 95 checks and reopened with
the sources hidden. No escaped defect was observed. Source review found
no full-fleet scans. The 12 SDK consumers delegated replacement and
snapshot projection to IncrementalGroups. The others updated the old
and new load contributions and enumerated pools for snapshots. Each
SDK consumer allocated 214 KiB across the measured loop. The allocation
figures exclude seeding, document publication and delivery.

## Reproduction

Prepend this directory to the project index study module path.
Use overview_study.py with the original six arguments, the index run as
previous, the native counts feed and a fresh output directory. Pass
`--control` to each action to include the concurrent comment-only arm.
Run prepare and compare packets/manifest.json to the seal before validate.
Each Cohesive starter built to an identical Release DLL with and without
the overview in the pinned .NET container. The grader uses its own
project. The SDK, driver and qualification controls are unchanged.

For newly authorized sessions, use live, grade and export. Copy the
exported results directory here. Run overview_results.py with the run
directory, then check_overview.py. The manifest records the SDK as
the arm for both Cohesive variants. The variant field identifies which
one received the overview. Draft and final discovery flags correspond
to the implementation and verification turns respectively. Only the
sealed sources and structured evidence are included with the study.
