# Why the starter changes the Load Search comparison

**GPT repeatedly rewrote part of the conventional reference. In its own chain it could reuse that work.** Cohesive edits were already small on reviewed starters. GPT spent more input tokens exploring and checking the SDK on two changes to its own code. Claude showed the opposite overall pattern.

## Hold the model and stage fixed

The [original comparison](FINDINGS.md) counted 12 reviewed pairs and 10 cumulative pairs. Removing Claude stages 13 and 14 from both sides reduces the reviewed saving from 34.1% to 28.5%. The missing follow-ups explain only part of the difference. Stage 8 provides one shared starting point per model and stack, so it cannot measure the effect of switching starters.

Each row compares identical stages across all four conditions. Charged tokens include uncached input and output, including unsuccessful submissions. Each session starts fresh. The cumulative session receives its own chain’s preceding source, without the preceding conversation or hidden grade.

| Model and stages | Reviewed C# | Reviewed Cohesive | Own C# | Own Cohesive | Cohesive saving, reviewed → own |
|---|---:|---:|---:|---:|---:|
| GPT 9–14 | 125,610 | 79,699 | 72,634 | 96,299 | 36.6% → −32.6% |
| Claude 9–12 | 78,724 | 66,326 | 81,988 | 58,110 | 15.7% → 29.1% |
| Both | 204,334 | 146,025 | 154,622 | 154,409 | 28.5% → 0.1% |

The saving fell from 58,309 to 213 tokens. Of that 58,096 decline, 49,712 (86%) came from cheaper conventional edits and 8,384 (14%) from more expensive Cohesive edits. This is an accounting breakdown. The two providers use different tokenizers and caches.

## What GPT did differently

| GPT stages 9–14 | Reviewed C# | Own C# | Reviewed Cohesive | Own Cohesive |
|---|---:|---:|---:|---:|
| Uncached input | 93,344 | 63,301 | 69,750 | 85,091 |
| Output | 32,266 | 9,333 | 9,949 | 11,208 |
| Shell commands | 36 | 28 | 39 | 45 |
| Added + deleted lines | 1,534 | 298 | 62 | 88 |
| Sum of starting LOC | 1,841 | 1,913 | 479 | 454 |

**Conventional C#**. The [reviewed reader](../../references/Conventional.cs#L209) joins carriers and customers onto loads. The [rules](../../requirements.md) allow bounded joins. GPT split those reads into separate keyed batches in [stage 8](results/gpt-Conventional-shared-8.cs#L251). All six cumulative submissions kept that design. Every reviewed follow-up started with the joins again and GPT split them again. The qualified starter already passed its preceding stage. These rewrites include discretionary work beyond the requested feature.

The conventional starters were slightly longer in GPT’s own chain, yet output dropped by 71%. Of the 52,976 tokens saved, 37,890 disappeared by the first usage report after a successful edited build and 15,086 afterward. Including stage 8 once in each complete cumulative chain still gives GPT 89,870 conventional versus 104,887 Cohesive tokens. The upfront rewrite matters but does not erase the crossover.

**Cohesive**. Uncached input accounts for 15,341 of the 16,600 extra tokens. Shell output rose from 171,611 to 226,875 bytes. Tool output size is a clue to what GPT read, without a one-to-one conversion to charged tokens. Line changes include moves and formatting.

| GPT feature | C# own minus reviewed | Cohesive own minus reviewed |
|---|---:|---:|
| 9 Account manager | −5,961 | −4,172 |
| 10 Facility aliases | −13,456 | +8,856 |
| 11 Equipment assignments | −12,218 | +2,472 |
| 12 Cancelled stops | −9,714 | +795 |
| 13 Shipment notes | −5,390 | +957 |
| 14 Route summary | −6,237 | +7,692 |

- **Stage 10**. GPT read more SDK documentation while building the composite join. Shell output rose from 26,601 to 62,977 bytes. Of the 8,856 extra tokens, 7,805 accrued through the first edited build. The [reviewed edit](results/gpt-Cohesive-independent-10.cs) kept a separate Visits helper. The [cumulative edit](results/gpt-Cohesive-cumulative-10.cs) inlined the traversal.
- **Stage 12**. Both Cohesive submissions made the same one-line filter change. The [reviewed C# edit](results/gpt-Conventional-independent-12.cs) changed 193 lines including the lookup rewrite. The [cumulative C# edit](results/gpt-Conventional-cumulative-12.cs) changed 11 lines around cancellation and affected owners. The former passed only on diagnostic replay.
- **Stage 14**. The [cumulative Cohesive solution](results/gpt-Cohesive-cumulative-14.cs) extracted Visits again to share it across views. The [reviewed solution](results/gpt-Cohesive-independent-14.cs) already had it. GPT changed 53 versus 27 lines and issued five versus two commands containing `dotnet run`. The observed edits and checks cannot tell us the exact token cost of losing the helper.

## How well does this generalize?

Claude retained the conventional joins through [cumulative stage 10](results/claude-Conventional-cumulative-10.cs) and split them at [11](results/claude-Conventional-cumulative-11.cs). Stage 12 alone accounts for 10,805 of the 11,480 increase in Claude’s Cohesive saving. Claude’s cumulative conventional stages 9 and 10 failed the manager overflow check. Stages 11 and 12 passed only on [diagnostic replay](sensitivity.json). There is no complete Claude chain.

Restricting to model-stage combinations where all four submissions passed the primary grader leaves five, all GPT. Cohesive saved 42,641 tokens on reviewed code and cost 16,426 extra on own code. Including the diagnostic passes gives eight combinations, with savings of 59,594 and 2,210 respectively. Selecting on success changes the model mix.

The [inline](../inline/sessions.csv) and [route naming](../names/sessions.csv) cohorts used the same six reviewed GPT conventional starter hashes. Conventional follow-ups on GPT’s own code were cheaper by 42,518 and 42,239 tokens respectively, versus 52,976 here. Cohesive’s own-code premium varied much more, from 56,831 to 16,310 to 16,600. SDK inputs changed between cohorts. There is one attempt per condition and later edits share ancestors. This supports a recurring conventional reuse advantage and leaves the exact SDK penalty uncertain.

## Follow-up experiment

The [completed 16-session experiment](structure/README.md) found fewer output tokens with separate lookups and reusable fragments. Only stage 12 reduced total tokens consistently. The original proposal follows.

At stages 10, 12 and 14, compare two qualified conventional starters differing only in joined versus separate keyed reads. Independently vary whether the Cohesive starter retains Visits at stage 14. Repeat with randomized order and unchanged tasks, SDK and grader. Measure correctness, charged input and output, edits outside the feature, and usage through the edited build. That would separate the effect of starter structure from variation in verification behavior.

## Reproduce

From the repository root, run `PYTHONPATH=. python3.13 relations/sequence/materialized-view/twelve/evolution/pilot/public/starters.py`. The [script](starters.py) checks cumulative source hashes and usage totals and prints the matched comparisons from archived records. Positive gap loss means the Cohesive advantage shrank. For private build splits, use the [driver environment](../README.md#local-reproduction) with the pilot directory on PYTHONPATH and append `--live "$RUN/live"`. This reuses the [build boundary](../stage10.py) and skips reviewed GPT Cohesive stage 13, which has no explicit edited build marker. Documentation and command observations come from local traces. No raw logs or additional model calls are needed for the token comparison.
