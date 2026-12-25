# Stage 21 rerun · Expiration in AsOf

**All eight Cohesive authors made the same one-line edit.** Each added the
exclusive end selector to the equipment relationship. The SDK now handles
gaps and the affected owners for corrections, inserts, deletes and moves.

```csharp
.AsOf(a => a.AssignedAt, n => n.EffectiveFrom, n => n.ExpiresAt);
```

Compare the [Cohesive](results/Cohesive-1-1-final.cs) and
[conventional](results/Conventional-1-1-final.cs) submissions for the
same starter pair. In the [previous cohort](../README.md), all eight
Cohesive authors implemented SQL views and transactional refresh logic.
Cohesive changed from 457,126 to 156,618 charged tokens and from 1,142
to 16 added plus removed lines. Conventional C# also changed across
cohorts, from 211,700 to 173,860 tokens and from 217 to 200 lines.
The rerun changed both the SDK and the [guide](guide.md), so it cannot
isolate their separate contributions.

## Implementation

| Across eight authors per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Charged tokens to draft | 131,154 | 124,572 |
| Charged tokens for review | 42,706 | 32,046 |
| Total charged tokens | 173,860 | 156,618 |
| Median tokens | 21,246 | 18,354.5 |
| Added plus removed lines | 200 | 16 |
| Median changed lines | 23 | 2 |
| Total changed regions | 56 | 8 |
| Median members changed | 3 | 1 |
| Median final application SLOC | 561.5 | 131 |
| Drafts changed during review | 3 | 0 |

Cohesive used 9.9% fewer charged tokens overall and fewer tokens in five
of eight pairs. With executable checks it used 73,319 versus 98,663,
lower in all four pairs. With build-only review it used 83,299 versus
75,197, higher in three pairs. The assignment came after the draft.
These small groups include variation in drafting effort, so the totals
cannot establish a causal effect of executable review.

| Starter | Review | C# tokens | Cohesive tokens | C# changed lines | Cohesive changed lines |
|---|---|---:|---:|---:|---:|
| 1 | build | 21,533 | 26,174 | 29 | 2 |
| 1 | exercise | 27,867 | 15,443 | 42 | 2 |
| 2 | build | 20,122 | 19,196 | 14 | 2 |
| 2 | exercise | 28,029 | 24,076 | 14 | 2 |
| 3 | build | 20,959 | 24,665 | 16 | 2 |
| 3 | exercise | 22,927 | 16,287 | 39 | 2 |
| 4 | build | 12,583 | 13,264 | 17 | 2 |
| 4 | exercise | 19,840 | 17,513 | 29 | 2 |

Charged tokens count uncached input plus output. Production scope compares
Search.cs against each author's own starter. Replacing one line counts as
one removal and one addition. SDK development, contract edits and temporary
checks are outside that measure. The [drafts, finals and scores](results/results.json)
include all 16 slots. No author reached a time or token limit.

## Comprehension and impact

| Across eight read-only reviews per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Current names and proposed names | 144/144 each | 144/144 each |
| Current and proposed owner sets | 79/80 each | 79/80 each |
| Changes identified | 96/96 | 96/96 |
| Unchanged observations excluded | 128/128 | 128/128 |
| Entire review correct | 7/8 | 7/8 |
| Charged tokens | 84,172 | 63,720 |

Conventional 1-1 omitted C for a deletion in event 4. Cohesive 3-2
omitted H for a market move in event 5. Both omitted the same owner
before and after the proposed change, preserving the change classification.
See the [predictions](reviews.json) and [answer key](reading.json).
The reviewers saw the original applications and a hypothetical change.
This measures agent comprehension of the inherited code. Human readability
and comprehension of the finished implementations remain open questions.

## Correctness and escaped defects

| Outcome | Conventional drafts / finals | Cohesive drafts / finals |
|---|---:|---:|
| All 77 checks and reopen passed on frozen driver | 3 / 2 | 8 / 8 |
| Unsupported SQL observation on frozen driver | 5 / 6 | 0 / 0 |
| Passed separately on diagnostic replay | 5 / 6 | — |
| Named behavioral failures observed | 0 / 0 | 0 / 0 |

The frozen observer could not classify scalar cutoffs, boolean guards
and a fifth aligned array for open ends. The [diagnostic observer](replay_native.py)
extends the prior scalar replay with optional casts, either flag polarity
and an aligned boolean array. It still requires typed parameters, matching
lengths and ordered paging. Two local names initially collided in the
diagnostic probe. Those builds failed before execution. Renaming them
allowed the [seven distinct sources](replay.json) to run without edits.
Their results cover all 11 unsupported checkpoints. Official scores remain
unchanged. We observed no escaped behavioral defects on either stack and
cannot infer a difference in defect rates.

The [dispatch replay](dispatch.json) independently ran the exact
[earlier runtime failure](../results/Cohesive-1-1-final.cs) against the
updated feed. It passed 77 checks and reopened. No cast or application
edit was needed. This regression check is outside the 32 new sessions.

## Reproduction and controls

The [implementation manifest](manifest.json) retains the original
[requirement](../requirement.md), [protocol](../protocol.md), trial order,
four starter pairs, review assignments, model, 60,000 charged token limit,
45-minute limit and driver. The only packet edit appended the generic
history example to the Cohesive guide. The private implementation feed
changed the Relations and PostgreSQL assemblies and Relations XML docs
at [3f03936a](https://github.com/cohesivesystems/cohesive/commit/3f03936a7c6facd1dcff187be1df9f530e8fa29f).
The conventional feed stayed identical. Independent reviewers saw the same
[questions](../questions.md) and no executable feed. No author saw the
review questions, hidden fixtures or grading results.

[Qualification](qualify_native.py) required both references to pass,
all eight unchanged starters to fail first at EV-21-1, and [five seeded
defects](faults.json) to fail at the intended checks. The conventional
reference carries the interval mutations because only that application
implements clipping directly. The Cohesive mutation drops the end selector.

With the original controller import paths, run `python3.13 -B check_native.py`
for offline reconciliation. The [read-only adapter](read_native.py)
uses the review controller first on the import path. The [implementation
adapter](native_expiry.py) uses the original stage 21 packet directory
and the revised locked feed. Both verify the previous packet hashes before
dispatch. Raw session logs and private dependency feeds stay local.
