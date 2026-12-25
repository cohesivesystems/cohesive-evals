# Stage 24 · Fleet pool dashboard

[Requirement](requirement.md) · [Protocol](protocol.md) · [Reference extension](Fleet.cs.txt) · [Independent checks](Checks.cs.txt)

We ran 16 fresh GPT-6.2 Sol implementation sessions on the
[first-repeat stage 23 applications](../README.md). Four matched pairs
each received build-only and executable verification in separate
sessions, under the same 45-minute and 60,000 charged-token limits.
The SDK and guide stayed fixed. Authors saw no hidden grades.
The grader independently checked both sealed drafts and finals.

A dispatcher wants to know how many distinct units are working in
each pool. If loads A and B both use truck 7 in Blue, dispatch needs
two assignments and one unit. Moving A to Red must leave truck 7
counted in Blue until B also leaves. Resolved type names have their
own independent counts.

The dashboard receives committed Load Search documents. It keeps an
in-memory contribution per load and reference counts per pool in the
shared example. Both applications expose the same data at this boundary.
The test covers maintaining a downstream summary. It excludes the cost
of computing, publishing and delivering a replacement document.

See also the [native incremental counts repeat](native/README.md).

## Matched outcome

**Both stacks passed on every first draft and final submission.** All
16 fresh GPT-6.2 Sol authors added the dashboard without editing any
existing methods. Every checkpoint passed all 95 checks and reopened
with the sources hidden. No escaped defect was observed.

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Drafts passing and reopening | 8/8 | 8/8 |
| Finals passing and reopening | 8/8 | 8/8 |
| Added methods | 40 | 44 |
| Existing methods edited or removed | 0 | 0 |
| Median allocation per 256 updates and snapshots | 161 KiB | 304 KiB |

[Submissions and grades](results/results.json) · [Paired comparisons](summary.json) · [Measurements](measurements.json)

Source review found all 16 finals replace only the affected load's
contribution and enumerate pools when returning a snapshot. None
rescanned the fleet. The [conventional](results/Conventional-2-1-final.cs)
and [Cohesive](results/Cohesive-2-1-final.cs) solutions for parent 2,
repeat 1, both used reference counts and allocated 304 KiB.

Across finals, the seven implementations sorting an array directly used
116–132 KiB. Eight ordering with LINQ used 304–320 KiB. One using a
sorted dictionary used 190 KiB. Five Cohesive authors and three conventional
authors chose LINQ ordering. These choices were observational. The timing
and allocation measurements cover only the consumer loop, outside
either stack's database work. All finals used less than 2% of the budget.

## What cost less

Cohesive used **16.6% fewer charged tokens overall** and fewer tokens in
five of eight pairs. Nearly all the difference came from input. The two
groups wrote very similar amounts of production code.

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Draft uncached input | 93,747 | 75,210 |
| Draft output | 10,220 | 10,145 |
| Verification uncached input | 22,741 | 19,563 |
| Verification output | 7,779 | 7,301 |
| Charged tokens | 134,487 | 112,219 |
| Median per session | 17,613.5 | 14,543.5 |
| Draft shell output in bytes | 271,537 | 143,254 |
| Production lines added | 729 | 737 |
| Production lines removed | 0 | 0 |

Uncached input accounts for 21,715 of the 22,268 tokens saved.
The shorter Cohesive starters are one plausible explanation. Every
conventional draft returned more shell output than its matched Cohesive
draft. Shell output includes other files and commands, and the charged
token count also depends on caching. This experiment does not isolate
the cost of reading Search.cs.

**The direction reversed on the second repeat.** Cohesive spent 54,024
tokens against 79,552 on the first four pairs, then 58,195 against
54,935 on the second four. Each parent switched verification conditions
and the dispatch order changed. Both repeats include two build-only
and two executable pairs. The pooled result is sensitive to these few
sessions.

| Parent / repeat | Verification | Tokens, C# / Cohesive | Added lines, C# / Cohesive |
|---|---|---:|---:|
| 2 / 1 | Executable | 19,004 / 17,379 | 77 / 94 |
| 3 / 1 | Build | 23,045 / 15,765 | 97 / 92 |
| 1 / 1 | Executable | 19,609 / 12,079 | 100 / 88 |
| 4 / 1 | Build | 17,894 / 8,801 | 104 / 95 |
| 2 / 2 | Build | 10,931 / 13,940 | 77 / 107 |
| 1 / 2 | Build | 11,707 / 15,147 | 101 / 76 |
| 4 / 2 | Executable | 17,333 / 11,069 | 80 / 78 |
| 3 / 2 | Executable | 14,964 / 18,039 | 93 / 107 |

All eight executable sessions recorded a successful scratch run. Only
[one author](results/Conventional-1-1-final.cs) revised production code
after the [draft](results/Conventional-1-1-draft.cs), moving ordering
from a sort on each snapshot to a sorted dictionary.

## Local qualification

Both [references](references.json) passed 95 checks and reopened. Each
allocated 331,776 bytes for the measured 256 replacements and snapshots
after seeding 40,000 assignments. The reference implementation is
identical on both stacks. These figures calibrate the 16 MiB ceiling.

All eight unchanged starters passed 90 inherited checks and failed on
the absent FleetPools API. The [four mutations](faults.json) respectively
miscounted distinct units, folded case-sensitive IDs, removed shared
members too soon and copied all load contributions on every snapshot.
The last mutation produced correct totals and failed the allocation check.

The first development run printed measurements before the JSON verdict,
so the grader could not read it. Qualification uses the corrected single
JSON result. Timings are diagnostic only.

## Reproduction

Add this directory and its pools ancestor to the original stage 23 module
paths. Use the [automatic getter study](../README.md) feed and run directory
as the locked dependencies and previous run. Pass the same six arguments
to fleet.py and fleet_study.py in order (matched, locked, matrix, binary,
previous, output). Use a fresh output directory. Run fleet.py with
references, controls and faults in sequence. Run fleet_study.py with
prepare and compare packets/manifest.json to [the seal](manifest.json)
before validate. Run check_fleet.py for offline checks.

After a newly authorized live run, use grade and export with the same
arguments. Copy the exported results directory beside this report,
run fleet_results.py with the output directory and run check_fleet.py
to verify the archived measurements. Raw prompts and sessions stay local.
