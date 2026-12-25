# Stage 22 · Independently expiring equipment names

**The absolute editing advantage grew. Predicting exactly which loads
would refresh was harder for Cohesive reviewers.** All drafts and finals
passed the same 84 checks and reopened. This study found no difference
in escaped defects.

[Stage 21](../native/README.md) added an exclusive end to one existing
history. [Stage 22](requirement.md) adds two more histories. An assignment
first looks for its equipment-by-market name, then a unit-wide name, then
a market-wide name, then the live catalog. Each history has independent
starts, gaps and corrections. A masked change must still refresh its owners.

## How the editing cost accumulated

| Production lines added plus removed | Conventional C# | Cohesive | Difference |
|---|---:|---:|---:|
| Stage 20 to the selected stage 21 starters | 178 | 16 | 162 |
| Stage 21 starters to stage 22 finals | 677 | 88 | 589 |
| Stage 20 directly to stage 22 finals | 825 | 104 | 721 |

The [direct comparisons](cumulative.json) follow each of eight final
submissions per stack back to its stage 20 ancestor. Each of four
stage 21 first-repeat starters appears twice. This differs from the
original stage 21 aggregate, which included both independent repeats.
Direct diffs count overlapping edits only once. A replacement counts
as one removal and one addition. Contracts, temporary tests and SDK code
are excluded.

Cohesive required 87% fewer changed lines on stage 22, down from 91%
fewer on the selected stage 21 parents. The absolute gap widened while
the percentage narrowed. The task also grew from changing one existing
relationship to adding two, so these two stages cannot establish a
scaling law.

All eight Cohesive authors changed 11 lines across three regions.
The [Cohesive example](results/Cohesive-1-1-final.cs) registers the
two tables, declares two lookups and edits the fallback expression.

```csharp
var unitName = extra.Optional<UnitName>()
    .On(a => a.EquipmentId, n => n.EquipmentId)
    .AsOf(a => a.AssignedAt, n => n.EffectiveFrom, n => n.ExpiresAt);
var marketName = extra.Optional<MarketName>()
    .On(a => a.Market, n => n.Market)
    .AsOf(a => a.AssignedAt, n => n.EffectiveFrom, n => n.ExpiresAt);
```

The [matched conventional example](results/Conventional-1-1-final.cs)
also handles source reads and reverse owner discovery in application code.
The conventional submissions changed 79–100 lines. The SDK already
provided the temporal behavior before this study began.

## Implementation and verification

| Across eight implementation sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Charged tokens to draft | 151,689 | 132,884 |
| Charged tokens for review | 48,488 | 50,113 |
| Total charged tokens | 200,177 | 182,997 |
| Median charged tokens | 25,160 | 23,471.5 |
| Median final application SLOC | 628 | 140 |
| Median members changed | 4 | 2 |
| Total changed regions | 40 | 24 |
| Drafts edited during review | 3 | 0 |
| Drafts passing all checks and readback | 8/8 | 8/8 |
| Finals passing all checks and readback | 8/8 | 8/8 |

Cohesive used 8.6% fewer charged tokens overall and fewer in five of
eight pairs. The difference arose during drafting. Review cost slightly
more in aggregate on Cohesive. The largest pair accounts for 12,026 of
the 17,180 tokens saved. This is weaker evidence than the consistent
reduction in production edits. Charged tokens are uncached input plus output.

| Starter | Review | C# tokens | Cohesive tokens | C# changed lines | Cohesive changed lines |
|---|---|---:|---:|---:|---:|
| 1 | build | 26,462 | 23,877 | 84 | 11 |
| 1 | exercise | 26,998 | 19,746 | 83 | 11 |
| 2 | build | 24,740 | 23,066 | 80 | 11 |
| 2 | exercise | 22,799 | 26,058 | 83 | 11 |
| 3 | build | 27,011 | 24,984 | 79 | 11 |
| 3 | exercise | 25,580 | 13,554 | 87 | 11 |
| 4 | build | 22,592 | 22,896 | 81 | 11 |
| 4 | exercise | 23,995 | 28,816 | 100 | 11 |

## Understanding the inherited code and predicting impact

Sixteen independent reviewers saw the stage 21 application and contract,
the [questions](questions.md), and the hypothetical [requirement](requirement.md).
The Cohesive packet retained its SDK guide. The authors who implemented
the change saw neither these questions nor the answers.

| Read-only outcome | Conventional C# | Cohesive |
|---|---:|---:|
| Well-formed responses | 7/8 | 8/8 |
| Entire response exact | 4/8 | 2/8 |
| Current assignment names | 126/126 | 143/144 |
| Current owner sets | 70/70 | 75/80 |
| Proposed assignment names | 126/126 | 144/144 |
| Proposed owner sets | 65/70 | 57/80 |
| Changed observations identified | 133/133 | 152/152 |
| Unchanged observations excluded | 63/63 | 72/72 |
| Charged tokens, all eight reviews | 79,587 | 35,413 |

Each well-formed response covers 18 displays and 10 events under each
rule. Conventional 3-2 included string method calls in its answer. The
JSON scorer left it ungraded and counted its cost. The per-observation
denominators exclude it. See the [sealed key](reading.json) and
[responses and scores](reviews.json).

The binary impact question was easy to get right while missing the exact
owners. For example, renaming the unit version at 15 affects B, C, L and P.
It expires at 25. Five Cohesive reviewers also included D, E and K,
apparently using the next start at 35 as the only upper bound. They
correctly predicted that some loads would change under the new rule.
For the market move, three conventional reviewers omitted one or more
owners on the former market. These are distinct maintenance risks.

A local inspection of command logs found that only one of eight Cohesive
reviewers explicitly opened or searched SDK.md. That reviewer answered
everything correctly, as did another who did not consult it. The question
specifically named Search.cs and Contract.cs. This could discourage
exploring the guide. The study cannot separate documentation discovery
from understanding of the API. A useful follow-up would randomize an
explicit pointer to the owner-window rule while holding the code fixed.

## Controls and reproducibility

The [manifest](manifest.json) preserves the previous SDK at 3f03936a,
both dependency feeds, guide, GPT-6.2 Sol controller, order, 60,000-token
and 45-minute limits. The first-repeat parents include three conventional
finals verified by the [stage 21 diagnostic replay](../native/replay.json).
The stage 22 observer incorporates that SQL coverage before dispatch and
checks single-key timeline paging. All eight inherited applications passed
the original 77 checks and failed first at EV-22-1. Both reviewed references
([C#](Conventional.cs), [Cohesive](Cohesive.cs)) passed all 84. The
[five seeded errors](faults.json) tested priority, missed changes, using only
the new end, clipping deletes and ignoring market expiry.

The [seven added checks](Layers.cs.txt) exercise masking and reveal,
exact distinct owners, empty and missing values, rollback on a later
page, retry, independent successors, moves and expiry boundaries.
All [drafts and finals](results/results.json) received direct grades.
No diagnostic regrading or replacement sessions were needed. Independent
authors sealed drafts before either build-only or executable review.
There was no grader feedback. All 32 sessions completed. Local controller
logs included skill-install warnings. The recorded application and review
packets were intact. Raw logs and dependency feeds remain local.

With the inherited study import paths, run `python3.13 -B check_layers.py`
to reconcile both archives and recompute cumulative scope offline.
[Qualification](qualify_layers.py), [prediction](read_layers.py) and
[implementation](layer_study.py) use the earlier controller and grader.
These results concern four paired applications and one model. They do
not measure human comprehension.
