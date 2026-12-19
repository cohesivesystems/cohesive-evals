# Stage 27 · Retroactive equipment holds

**Cohesive used fewer charged tokens and changed fewer production lines
in all eight pairs.** Both stacks passed all 115 checks and the
source-isolated reopen on every draft and final. No escaped defect was
observed on either stack, so this task cannot distinguish defect rates.

[Requirement](requirement.md) · [Protocol](protocol.md) · [Manifest](manifest.json) · [Delivery](delivery.json) · [Submissions and scores](results/results.json) · [Measurements](measurements.json) · [Paired metrics](summary.json)

## Matched results

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Passing drafts / passing finals | 8 / 8 | 8 / 8 |
| Additions / deletions | 160 / 64 | 65 / 16 |
| Lines changed | 224 | 81 |
| Changed regions | 72 | 32 |
| Methods edited / added / dropped | 32 / 2 / 2 | 24 / 0 / 0 |
| Net lines added since stage 23 | 1,668 | 452 |
| Median KiB per 256 dashboard updates | 1,426 | 1,250.6 |
| Writing tokens | 167,537 | 101,962 |
| Verification tokens | 52,671 | 54,410 |
| Charged tokens | 220,208 | 156,372 |
| Median charged per session | 27,481 | 18,450.5 |

Cohesive authors changed 64% fewer lines in 56% fewer regions and
used 29% fewer charged tokens. Writing took fewer tokens in all eight
pairs, verification in three. The token difference appeared in both
verification modes. Build-only sessions used 70,251 versus 100,352
and executable sessions used 86,121 versus 119,856.

These are sums over eight changes per stack unless marked as medians.
Each extends its own [stage 26 final](../README.md). Two chains share
each of four stage 23 parents. The results describe one GPT-6.2 Sol
cohort and one change. Diff size measures application change scope,
excludes SDK code and cannot establish human comprehension.

## What changed in the applications

All eight Cohesive authors registered the new table and joined its history
directly from the assignment. The [first submission](results/Automatic-2-1-final.cs)
uses the existing AsOf interval and owner lookup semantics. Every author
also wrote the equivalent of this expression for eligible loads.

```csharp
current.AdditionalEquipment.Where(a => a.HoldReason is null).ToArray()
```

The null check keeps an empty reason effective. Dispatch must drop the
row before counting owners, unnamed equipment and sharing, while the
other reports still see it. CountWhere affects one measure. A predicate
on IncrementalGroups that filters before group creation could remove
the temporary array and keep all three measures consistent.

Conventional authors also reused temporal infrastructure. Six used
existing history readers, as in [pair 2 / 1](results/Conventional-2-1-final.cs).
Both trial 4 authors added a [bounded lateral lookup](results/Conventional-4-2-final.cs)
for the current page's equipment and timestamps. The new queries select
the latest start before testing expiration. The applications route old
and new images through inherited owner lookups. Dispatch eligibility is
checked in loops or retained in contributions for later removal.

The allocation interval covers 256 updates and three reports in memory
with no holds. Each Cohesive final added 21,320 bytes over its
[stage 26 parent](../measurements.json). This comparison includes all
application edits. It cannot isolate the array cost or estimate the
cost of a retroactive database correction.

## Pair detail

Each cell gives charged tokens / lines added plus removed / net growth
since stage 23 / changed regions. Regions ignore whitespace and blank
lines. Signature changes may appear as a dropped and added method.

| Trial / repeat | Verification | Conventional C# | Cohesive |
|---|---|---:|---:|
| 2 / 1 | exercise | 32,006 / 18 / 191 / 6 | 26,258 / 11 / 55 / 4 |
| 3 / 1 | build | 22,557 / 22 / 192 / 7 | 15,499 / 10 / 62 / 4 |
| 1 / 1 | exercise | 35,903 / 43 / 229 / 14 | 23,928 / 10 / 56 / 4 |
| 4 / 1 | build | 21,869 / 26 / 216 / 8 | 17,851 / 10 / 54 / 4 |
| 2 / 2 | build | 30,932 / 17 / 210 / 6 | 18,253 / 10 / 62 / 4 |
| 1 / 2 | build | 24,994 / 30 / 216 / 9 | 18,648 / 10 / 56 / 4 |
| 4 / 2 | exercise | 21,979 / 32 / 203 / 11 | 18,744 / 10 / 53 / 4 |
| 3 / 2 | exercise | 29,968 / 36 / 211 / 11 | 17,191 / 10 / 54 / 4 |

All eight executable reviews recorded a successful scratch run. Both
authors in 3 / 2 first encountered a failed scratch assertion. Every
final matched its draft byte for byte. No sessions were replaced and
no checks were blocked.

## Cache accounting

Charged tokens sum uncached input and output. Cohesive had a higher
first-request charge and used fewer tokens on later requests. The
[initial counters](initial_usage.json) separate these effects.

| Requests | Stack | Input | Cached | Reuse | Uncached | Output | Charged |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Conventional | 142,112 | 114,176 | 80.34% | 27,936 | 608 | 28,544 |
| First | Cohesive | 142,760 | 110,592 | 77.47% | 32,168 | 628 | 32,796 |
| Later | Conventional | 2,792,547 | 2,622,830 | 93.92% | 169,717 | 21,947 | 191,664 |
| Later | Cohesive | 2,172,503 | 2,062,318 | 94.93% | 110,185 | 13,391 | 123,576 |
| All | Conventional | 2,934,659 | 2,737,006 | 93.26% | 197,653 | 22,555 | 220,208 |
| All | Cohesive | 2,315,263 | 2,172,910 | 93.85% | 142,353 | 14,019 | 156,372 |

## Qualification and reproduction

Both [reference adaptations](reference27.py) [passed and reopened](references.json).
All 16 unchanged starters passed 108 inherited checks and failed EV-27-1.
The [four planted faults](faults.json) exposed an inclusive endpoint,
an empty reason treated as absent, counting a held row first and a
skipped correction. The [driver](Checks.cs.txt) checks rollback, retry,
moves, gaps and report isolation. The host delivers published documents
after commit. Automatic delivery and atomic database-to-dashboard updates
are outside this test.

Use the [previous environment](../README.md), placing this directory
first on the Python path. Keep the same [SDK](../sdk.txt), feed, guide
and capability index. The inherited controller stage field remains 14
for the base application. The packet adds the stage 27 contract and
schema and uses the corresponding stage 26 submission as Search.cs.

Pass the matched, locked, matrix, binary, previous and fresh output
directories in that order after each action. Use the contextual stage
26 run as previous. Run holds27.py with references, controls and faults
and compare to the archive. Run holds_study.py with prepare, compare
the manifest, then validate and probe. A separately authorized repeat
uses live, grade and export. Copy the exported results directory to an
analysis checkout. Run holds_results.py with the run directory, then
check_holds.py to verify the archive. Raw logs and packets stay local.
