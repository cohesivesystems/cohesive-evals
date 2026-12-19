# Stage 28 · Sharing severity

**Cohesive authors changed 41% fewer production lines in 41% fewer
regions.** All eight pairs favored Cohesive on both measures. Charged
token use was closer, with a 5.3% difference overall and a reversal in
the executable subset. Both stacks passed every check on every draft
and final. This task did not distinguish escaped defect rates.

[Submissions and scores](results/results.json) · [Measurements](measurements.json) · [Paired metrics](summary.json) · [Instruction delivery](delivery.json)

## Matched comparison

| Eight GPT-6.2 Sol sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Passing drafts / passing finals | 8 / 8 | 8 / 8 |
| Added / removed production lines | 387 / 205 | 300 / 51 |
| Changed lines | 592 | 351 |
| Changed regions | 98 | 58 |
| Methods edited / added / dropped | 40 / 33 / 2 | 24 / 16 / 0 |
| Net application lines added since stage 23 | 1,848 | 688 |
| Median KiB per 256 updates with seven reads each | 3,738 | 2,374.2 |
| Writing tokens | 138,643 | 127,747 |
| Verification tokens | 32,739 | 34,468 |
| Charged tokens | 171,382 | 162,215 |
| Median charged per session | 22,492 | 19,322 |

All 32 checkpoints passed 121 checks and reopened with sources hidden.
Each final was byte-identical to its draft. Every executable reviewer
recorded at least one successful scratch run. There were no replacement
sessions, blocked checks or setup failures. Four stage 23 ancestors
underlie the eight pairs. These measurements describe application
change scope on one task. They exclude SDK implementation work and
do not measure human comprehension.

## How authors maintained the counts

Source review found no equipment or load rescans at read time. Conventional
authors maintained counters as equipment gained or lost owners. For
example, [pair 2 / 1](results/Conventional-2-1-final.cs) reused one update
helper for both sets of counters. Cohesive authors used the existing
owner-threshold measure. Seven spelled out the three thresholds for
each report, as in [pair 1 / 2](results/Automatic-1-2-final.cs). The
[eighth](results/Automatic-4-1-final.cs) iterated over the levels during
construction. All eight maintained six measures. A single declaration
per report could reduce repeated selectors and let the SDK share owner
counts across levels. That optimization has not been benchmarked.

Each Cohesive final allocated 2,431,160 bytes in the seven-read interval,
less than seven of the conventional finals. The [conventional 1 / 1
final](results/Conventional-1-1-final.cs) used 1,389,696 bytes, matching
the conventional reference and beating every Cohesive submission.
These are in-memory allocation measurements, excluding database work.

## Paired observations

Each cell gives charged tokens / lines added plus removed / net lines
since stage 23 / changed regions. Diff regions ignore whitespace and
blank lines. Signature changes can count as a dropped and added method.

| Trial / repeat | Verification | Conventional C# | Cohesive |
|---|---|---:|---:|
| 2 / 1 | exercise | 25,569 / 90 / 207 / 12 | 25,058 / 44 / 88 / 7 |
| 3 / 1 | build | 23,380 / 92 / 224 / 14 | 20,727 / 41 / 97 / 7 |
| 1 / 1 | exercise | 23,381 / 62 / 257 / 13 | 25,437 / 42 / 89 / 7 |
| 4 / 1 | build | 18,895 / 93 / 233 / 12 | 15,206 / 38 / 74 / 7 |
| 2 / 2 | build | 16,737 / 59 / 235 / 10 | 16,436 / 48 / 91 / 8 |
| 1 / 2 | build | 21,604 / 68 / 234 / 15 | 14,085 / 47 / 79 / 7 |
| 4 / 2 | exercise | 11,980 / 58 / 225 / 9 | 27,349 / 49 / 84 / 8 |
| 3 / 2 | exercise | 29,836 / 70 / 233 / 13 | 17,917 / 42 / 86 / 7 |

## Cache and verification

Cohesive used fewer charged tokens in six pairs, including all four
build-only pairs (66,454 versus 80,616). In the four executable pairs,
Cohesive used 95,761 versus 90,766. Pair 4 / 2 had the largest gap.
Its opening request used 8,214 uncached input tokens on Cohesive and
187 on conventional C#. All sessions are included.

Charged tokens sum uncached input and output. Of the 9,167-token
overall difference, 7,094 came from [first requests](initial_usage.json).
Including cached input, gross usage was 2,339,458 tokens for Cohesive
and 2,154,301 for conventional C#. The cohort gives limited evidence
for a repeatable reduction in token use.

| Requests | Stack | Input | Cached | Reuse | Uncached | Output | Charged |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Conventional | 144,856 | 103,680 | 71.57% | 41,176 | 606 | 41,782 |
| First | Cohesive | 145,584 | 111,616 | 76.67% | 33,968 | 720 | 34,688 |
| Later | Conventional | 1,989,075 | 1,879,239 | 94.48% | 109,836 | 19,764 | 129,600 |
| Later | Cohesive | 2,170,478 | 2,065,627 | 95.17% | 104,851 | 22,676 | 127,527 |
| All | Conventional | 2,133,931 | 1,982,919 | 92.92% | 151,012 | 20,370 | 171,382 |
| All | Cohesive | 2,316,062 | 2,177,243 | 94.01% | 138,819 | 23,396 | 162,215 |

## Requirement and example

Operations can now switch between watch (two loads), escalation (three)
and critical (four). A unit counts once at every level it reaches. For
example, suppose four loads in the same carrier and pool have an unnamed
assignment for the same unit. One assignment is held and another load
has only a single visible stop. Contention reaches critical. Dispatch
reaches watch only. A named-only Dispatch group remains visible with
zero shared unnamed units.

[Requirement](requirement.md) · [Protocol](protocol.md) · [Reference code](severity_reference.py) · [Independent checks](Checks.cs.txt) · [Packet manifest](manifest.json)

## Qualification

Both [references](references.json) passed the 115 inherited and six new
checks and reopened with the source tables hidden. The conventional
reference adjusts a counter only when membership crosses that level.
The Cohesive reference declares one owner-threshold measure per level
and report, retaining the group filter and the unnamed-only selector.
Both keep the parameterless calls at level two.

The separate seven-read interval uses 10,000 loads, including held
assignments, with 32 warmup and 256 measured replacements. It measures
calling-thread allocation for Replace, Snapshot and both reports at all
three levels. The conventional reference allocated 1,389,696 bytes and
Cohesive allocated 2,431,160 bytes. The 16 MiB ceiling guards against
large allocations. It cannot detect every per-read scan.

| Check | Required behavior |
|---|---|
| EV-28-1 | Both overloads and invalid levels on empty state |
| EV-28-2 | Distinct owners, duplicates, increasing severity, replay and reused buffers |
| EV-28-3 | Held, named and single-stop assignments affect the two reports differently |
| EV-28-4 | Moves, demotions, removals, null and empty keys, retained results |
| EV-28-5 | Seven reads after each update, final full recomputation and isolation |
| EV-28-6 | Seven-read allocation ceiling |

All 16 unchanged stage 27 applications passed the inherited checks and
failed EV-28-1 on the missing overloads. The [four planted faults](faults.json)
exercised acceptance of level five, always reading the watch count,
counting named units at higher levels, and missing the downward transition
from three owners. The latter two were detected on the third distinct
load, including a replay of its contribution.

## Reproduction

Use the [stage 27 filter environment](../README.md) with this directory
first on the Python path and the stage 27 filter run as previous. Use
the same six arguments in order after the action (matched directory,
locked feed, public-plan matrix, pinned binary, previous run, fresh
output). Pair the public-plan driver with its original qualification
matrix. The archived base application stage field remains 14.

Run severity28.py with references, controls and faults, then compare
the resulting source hashes, scorer, grades and planted failures.
Run severity_study.py with prepare, compare the manifest, then validate
and probe. For an authorized cohort use live, grade and export. Copy
the export into an analysis checkout, run severity_results.py with the
run directory and verify with check_severity.py. Raw logs and private
author packets remain local.
