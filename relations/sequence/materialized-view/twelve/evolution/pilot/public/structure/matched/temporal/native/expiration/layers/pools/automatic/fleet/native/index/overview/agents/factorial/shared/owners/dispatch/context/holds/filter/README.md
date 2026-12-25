# Stage 27 · Filter rows before grouping

**All eight Cohesive authors used the group predicate in their first
drafts.** None built a temporary assignment list for Dispatch. Both
stacks passed all 115 checks and the source-isolated reopen on every
draft and final. No escaped defect was observed on either stack.

[Submissions and scores](results/results.json) · [Measurements](measurements.json) · [Paired metrics](summary.json) · [Instruction delivery](delivery.json)

## Matched comparison

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Passing drafts / passing finals | 8 / 8 | 8 / 8 |
| Additions / deletions | 160 / 66 | 52 / 16 |
| Changed production lines | 226 | 68 |
| Changed regions | 72 | 32 |
| Methods edited / added / dropped | 32 / 2 / 2 | 16 / 0 / 0 |
| Net application lines added since stage 23 | 1,666 | 439 |
| Median KiB per 256 dashboard updates | 1,426 | 1,233.4 |
| Writing tokens | 159,882 | 89,592 |
| Verification tokens | 62,435 | 54,052 |
| Charged tokens | 222,317 | 143,644 |
| Median charged per session | 26,501 | 18,179 |

Cohesive used 35% fewer charged tokens and changed 70% fewer lines in
56% fewer regions. All eight pairs favored Cohesive on each of these
measures. Verification alone took fewer tokens in six pairs. The four
build-only pairs used 66,803 versus 109,294 charged tokens. The four
executable pairs used 76,841 versus 113,023.

In [pair 2 / 1](results/Automatic-2-1-final.cs), the predicate sits
beside the group key. The author could leave the replacement call and
the three measures alone. The [conventional implementation](results/Conventional-2-1-final.cs)
reused history helpers and skipped held assignments inside its contribution
logic. Both retained held assignments in the other reports.

## What changed since the first cohort

On the [same starters](../summary.json), Cohesive edits fell from 81
lines to 68. Seven changes were smaller and one tied. The same 32
regions changed, with 16 methods edited instead of 24. All eight earlier
Cohesive submissions had allocated a filtered array. All eight fresh
finals matched the native reference at 1,262,968 bytes.

Cohesive charges fell from 156,372 to 143,644, with five of eight sessions
using fewer tokens. The first requests account for 7,479 of the 12,728
token reduction. First-request cache reuse rose from 77.47% to 82.80%.
Conventional charges went from 220,208 to 222,317. Cache variation,
fresh model samples and the simultaneous documentation change limit
attribution of the token difference to the SDK.

These are eight matched GPT-6.2 Sol pairs with four common stage 23
ancestors. Diff size excludes SDK work. This study cannot distinguish
defect rates or establish human comprehension.

## Pair detail

Cells show charged tokens / lines added plus removed / net growth since
stage 23 / changed regions. Regions ignore whitespace and blank lines.
Signature changes can appear as a dropped and added method.

| Trial / repeat | Verification | Conventional C# | Cohesive |
|---|---|---:|---:|
| 2 / 1 | exercise | 32,110 / 18 / 191 / 6 | 24,004 / 8 / 52 / 4 |
| 3 / 1 | build | 27,256 / 28 / 192 / 8 | 22,277 / 10 / 62 / 4 |
| 1 / 1 | exercise | 31,327 / 45 / 231 / 14 | 17,629 / 9 / 55 / 4 |
| 4 / 1 | build | 22,947 / 26 / 216 / 8 | 13,408 / 8 / 52 / 4 |
| 2 / 2 | build | 25,231 / 19 / 212 / 6 | 10,857 / 9 / 61 / 4 |
| 1 / 2 | build | 33,860 / 32 / 210 / 10 | 20,261 / 8 / 54 / 4 |
| 4 / 2 | exercise | 25,746 / 32 / 203 / 11 | 16,479 / 8 / 51 / 4 |
| 3 / 2 | exercise | 23,840 / 26 / 211 / 9 | 18,729 / 8 / 52 / 4 |

All eight executable reviews reached a successful scratch run. One
conventional author first encountered a scratch compilation error.
Every final was byte-identical to its draft. No sessions were replaced
and no checks were blocked. Two local grader setup attempts rejected
mismatched scorer inputs before any grade was recorded. The public-plan
matrix and its matching driver produced the sealed scorer and image
hashes on all 32 checkpoints.

Charged tokens sum uncached input and output. [First-request counters](initial_usage.json)
are reported separately from later requests.

| Requests | Stack | Input | Cached | Reuse | Uncached | Output | Charged |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Conventional | 142,112 | 109,568 | 77.10% | 32,544 | 529 | 33,073 |
| First | Cohesive | 142,840 | 118,272 | 82.80% | 24,568 | 749 | 25,317 |
| Later | Conventional | 2,706,802 | 2,538,747 | 93.79% | 168,055 | 21,189 | 189,244 |
| Later | Cohesive | 2,027,865 | 1,922,113 | 94.79% | 105,752 | 12,575 | 118,327 |
| All | Conventional | 2,848,914 | 2,648,315 | 92.96% | 200,599 | 21,718 | 222,317 |
| All | Cohesive | 2,170,705 | 2,040,385 | 94.00% | 130,320 | 13,324 | 143,644 |

## Application example

The [original equipment hold study](../README.md) found that each
Cohesive author built a temporary collection to keep held assignments
out of Dispatch. One held assignment could otherwise create an empty
group or contribute to a count of equipment shared by two loads.

The [SDK change](https://github.com/cohesivesystems/cohesive/commit/41f22095962fcee305a886b14e447644bed85185)
lets Dispatch select eligible rows before grouping or measuring them.
The load still supplies its carrier and the two-stop rule still applies
to the entire load. All other reports receive the original assignments.

```csharp
readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>
    .WithContext<string?> dispatchGroups = new(
        (carrier, assignment) => (carrier, assignment.Pool),
        where: a => a.HoldReason is null);
```

[Requirement](../requirement.md) · [Repeat protocol](protocol.md) · [SDK guide](guide.md) · [Capability index](index.md) · [Packet manifest](manifest.json)

## Local qualification

Both [updated references](references.json) passed 115 checks and reopened
with sources hidden. All 16 unchanged starters passed the inherited
108 checks and stopped at EV-27-1. The [four seeded defects](faults.json)
failed at their original checks. The [reference transformation](filter_controls.py)
changes only the Cohesive grouping declaration and the list passed to it.

The original reference was also [run on the new SDK](array-references.json)
to isolate the effect of changing the application. The measured interval
covers 256 in-memory dashboard updates without holds. Database work and
retroactive corrections are outside this interval.

| Cohesive reference | First report (bytes) | Two reports (bytes) | Three reports (bytes) |
|---|---:|---:|---:|
| Previous SDK, array | 540,672 | 641,024 | 1,280,600 |
| Updated SDK, array | 542,720 | 643,072 | 1,284,288 |
| Updated SDK, predicate | 542,720 | 643,072 | 1,262,968 |

On the same SDK, the predicate saved 21,320 bytes. The new SDK added
3,688 bytes with identical array-based code, leaving a net saving of
17,632 bytes (1.38%) against the original. The contribution now records
the number of accepted rows. Capacity after the first match can still
include space for later rejected rows. No second pass is required.

## Reproduction

Use the [stage 27 environment](../README.md) and put this directory first
on the Python path. Use the original stage 27 run as previous. Copy the
original feed and replace the Cohesive Relations assembly and XML from
the [pinned SDK](sdk.txt) Release build. Pass the same six directory and
binary arguments as before. Run filter_controls.py with references,
controls and faults. For the array comparison run the original holds27.py
with references and a separate output directory on the same new feed.
Compare sources, scorer, outcomes and allocations. Timing can vary.

Run filter_study.py with prepare, compare the manifest, then validate
and probe. A separately authorized cohort uses live, grade and export.
Copy the exported results to an analysis checkout and run filter_results.py
with the run directory, then check_filter.py. Raw logs and packets stay local.
