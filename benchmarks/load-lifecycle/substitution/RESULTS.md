# Stage 3 · Equipment substitution results

**All 16 finals passed all 29 obligations.** Each preserved 19 inherited
behaviors and passed three direct and seven interaction checks. We observed
no escaped defects on these histories. The first builds exposed a recurring
Cohesive expression translation problem.

[Method](METHOD.md) · [Packets and tool hashes](manifest.json) ·
[Scores](scores.json)

Authors transferred in-transit loads to replacement equipment while
preserving partial deliveries, historical assignments, exclusive vehicle
reservations, command identity and current search results across restart.

## First builds and repairs

| Stack | First build passed all checks | Built unchanged starter | Initialization failed | Final passed all checks |
|---|---:|---:|---:|---:|
| Conventional C# | 4/4 | 0 | 0 | 4/4 |
| Cohesive C# | 0/4 | 2 | 2 | 4/4 |
| Conventional TypeScript | 4/4 | 0 | 0 | 4/4 |
| Alchemy Domain | 4/4 | 0 | 0 | 4/4 |

All 12 passing first builds were byte-identical to their own finals.
Cohesive blocks 2 and 4 ran the first build on unchanged stage 2 code.
These are missed implementation checkpoints. We cannot determine whether
their first attempted implementations would have passed.

The drafts in Cohesive blocks 1 and 3 both compiled. On the first
Create, the application initialized its transitions. The SDK threw
`TransitionExpressionTranslationException` on the null-coalescing operator
in the substitution guard. A fresh process and database reproduced both
exceptions. No individual business verdict is inferred for these drafts.

Both authors fixed the problem with their own verification before grading.

- Block 1 modeled the presence of a
  prior substitution explicitly and kept the time guard inside the transition.
- Block 3 evaluated the lower bound in
  ordinary C# and passed eligibility into the transition. Blocks 2 and 4
  also checked the lower bound outside the transition.

The expression `s.AssignedFrom ?? s.Start` naturally captures the rule.
Supporting it in transition guards is a specific SDK opportunity.
The two failures arose on the same starting source. They do not estimate
how often the problem occurs across projects.

## Effort

Medians over four completed GPT-6.2 Sol sessions per stack. Changed lines
count additions plus removals against each author's stage 2 final.
Post-check usage includes verification and explanation. An early baseline
build puts nearly all implementation work after that checkpoint.

| Stack | Charged tokens | Post-check charged | Changed lines | Changed regions | Final lines |
|---|---:|---:|---:|---:|---:|
| Conventional C# | 11,802 | 5,676 | 22 | 4 | 85 |
| Cohesive C# | 14,677.5 | 9,035.5 | 33.5 | 8.5 | 122.5 |
| Conventional TypeScript | 7,939.5 | 2,340 | 24.5 | 4 | 88.5 |
| Alchemy Domain | 12,867.5 | 5,041 | 37 | 11 | 150 |

Totals over the four sessions follow. Charged tokens equal gross tokens
minus cached input. Output is included in gross.

| Stack | Gross | Cached input | Output | Charged |
|---|---:|---:|---:|---:|
| Conventional C# | 540,803 | 491,935 | 9,884 | 48,868 |
| Cohesive C# | 696,807 | 636,803 | 12,321 | 60,004 |
| Conventional TypeScript | 408,029 | 375,776 | 6,505 | 32,253 |
| Alchemy Domain | 540,889 | 487,931 | 12,047 | 52,958 |

Cohesive used 22.8% more charged tokens than conventional C# overall,
with higher usage in three of four blocks. Alchemy used 64.2% more than
conventional TypeScript and used more in every block. The protocol does
not isolate the cost of translation errors from verification choices,
cache reuse or application structure.

All 16 finals were distinct within their stack. The starting code had one
distinct version per C# stack, four for conventional TypeScript and two
for Alchemy. This small cumulative calibration has no separation on final
correctness. It exercises serial commands and cold restart. Concurrent
writes and crash points within a commit remain outside this stage.
