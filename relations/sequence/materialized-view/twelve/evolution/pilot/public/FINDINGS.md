# Load Search authoring with public compiled plans

**[Stage 17 controlled repair](structure/matched/repair/README.md).** Build-only reviewers repaired 20/20 faulty applications and executable reviewers 18/20. Both failures were Cohesive moves. Four edits intended to accommodate shared customers broke a distinct-customer overflow check, including three edits to clean controls. Reverting only the page cap fixed all four in separate replays.

**[Stage 16 dispatch labels](structure/matched/labels/README.md).** All 16 drafts and finals passed. Neither review condition had an observed defect to repair. Cohesive changed 49.1% fewer lines at nearly identical total charged cost. All eight authors assigned executable review ran checks, with different coverage of production logic.

**[Inferred preview limits and empty tables](structure/matched/visibility/inferred/README.md).** All 16 drafts and finals passed. Cohesive changed 45.1% fewer lines and used 4.4% more charged tokens. Seven of eight authors opted into empty tables and all eight supplied explicit limits. Cohesive authors ran extra offline checks.

**[Shared samples by default](structure/matched/visibility/defaults/README.md).** All 16 first drafts and finals passed. Cohesive changed 44.8% fewer lines and used 17.9% more charged tokens than conventional C#. Five authors previewed successfully without unrelated-table or row-limit errors. Verification accounted for 71.8% of the token gap.

**[Shared offline preview rerun](structure/matched/visibility/shared/README.md).** All 16 final applications passed. Four authors used the shared dataset and none encountered unrelated-table errors. Both strict-mode preview users did. Verification cost remained higher for Cohesive, and opening cache differences exceeded the overall token gap.

**[Divergent stop visibility](structure/matched/visibility/README.md).** All 16 authors passed on the first draft. Cohesive used 44.4% fewer added and deleted application lines but 25.3% more charged tokens. Verification accounted for 72.8% of the gap. Four Cohesive authors needed retries to run their offline examples.

**[Defect prevention during stop cancellation](structure/matched/prevention/README.md).** All 16 first drafts passed. Each Cohesive author changed one predicate. Each conventional author coordinated four. Separate omissions reproduced three opportunities for unnecessary refreshes. Drafting tokens were nearly equal and verification brought Cohesive's total 11.6% above conventional.

**[Symptom-only diagnosis and repair](structure/matched/defects/incidents/README.md).** Given a single dispatcher report, GPT located all 12 seeded sites per stack and repaired all eight faulty applications per stack. Two-site charged tokens were nearly equal. Both stacks' reviewers missed an interaction in their explanations of how one defect could hide the other.

**[Matched defect prevention, diagnosis and repair](structure/matched/defects/README.md).** GPT located and repaired all eight seeded defects per stack and left all four clean controls unchanged. Cohesive used 22.3% fewer charged tokens on faulty cases despite spending more on repair and verification. Separate probes found earlier rejection of two mistakes and no separate reverse filter to keep in sync.

**[Matched read-only GPT review](structure/matched/review/README.md).** Both arms correctly predicted all 48 refresh sets and all eight change-impact sets. Conventional C# was fully correct in 8/8 sessions and Cohesive in 7/8. Opening cache differences exceeded the 3.3% aggregate token gap. These tasks showed no clear comprehension or cost advantage.

**[Relationship guidance and offline verification](structure/matched/paths/README.md).** All 32 fixed-starter GPT sessions passed. Relationship notes alone reduced charged tokens by 27.2% versus the fresh control. The original runner alone added 3.6%. A [separate fitness pilot](structure/matched/quality/PLAN.md) measures edit dispersion and application structure. Shared grading remains unchanged.

**[Cumulative GPT follow-up](structure/matched/chains/README.md).** When each arm extended its own preceding submission through stages 8–14, Cohesive used 16.2% more charged tokens despite 81.5% fewer edited lines. Conventional C# was cheaper in three of four complete chains. Cohesive passed all 28 primary grades. A single inherited alias query accounted for all three unsupported conventional grades and all three passed diagnostic replay.


**[Seven-stage GPT follow-up with revised reviewed starters](structure/matched/broad/README.md).** Across 28 new pairs, Cohesive used 22.0% fewer charged tokens and cost less in 23 pairs. Route search accounted for nearly half the savings. The primary grader passed 52 of 56 submissions. One fixture timeout and three unsupported observations passed in separate replays. This cohort is separate from the original multi-model pilot below.


**Across 24 matched pairs, Cohesive used 22.6% fewer charged tokens.** Most savings came when authors started from reviewed references. On changes to their own prior submissions, the two arms used almost identical totals. The Claude conventional chain stopped at a provider limit, so those paired totals omit its final two stages in both arms.

The [52-slot schedule](manifest.json) produced [50 graded submissions](results/results.json), one interrupted attempt and one blocked successor. All 50 graded sessions completed within budget. The [session table](sessions.csv) includes both unpaired submissions. Each matched pair uses the same model, stage and starter mode. Totals include unsuccessful attempts and count each shared stage 8 start once.

## Matched effort and correctness

| Model | Pairs | Conventional tokens | Cohesive tokens | Change | Conventional primary passes | Conventional after replay | Cohesive passes |
|---|---:|---:|---:|---:|---:|---:|---:|
| GPT | 13 | 215,480 | 184,586 | −14.3% | 12 | 13 | 13 |
| Claude | 11 | 227,428 | 158,384 | −30.4% | 5 | 7 | 11 |
| Combined | 24 | 442,908 | 342,970 | −22.6% | 17 | 20 | 24 |

Three conventional submissions used valid SQL forms the frozen observer could not classify. Each passed an exploratory replay. All other primary grades stand. Among the 17 pairs that passed on both sides under the frozen observer, Cohesive used 233,121 tokens versus 307,196 (24.1% fewer). After replay, 20 pairs passed on both sides. Cohesive used fewer tokens in 15 of those pairs, consuming 278,416 versus 381,636 (27.0% fewer).

Charged tokens are uncached input plus output. Across the 24 pairs, uncached input fell from 328,346 to 298,997 and output fell from 114,562 to 43,973. Lower output accounts for 70,589 of the 99,938 tokens saved. Cohesive used more shell commands, 146 versus 126. Tokenizers and caching differ between providers. These numbers describe usage in this cohort and do not estimate dollar cost.

### Where the savings came from

In a [48-session component study](structure/swaps/README.md) starting with the complete GPT-authored C# implementation, swapping in the reviewed reader and projection raised charged tokens 28.2% across 24 matched pairs. The difference was largest at stage 14.

In a [48-session follow-up](structure/page-keys/README.md), passing customer and equipment keys into the reviewed helpers closed 78.8% of the reader gap measured in that cohort. The stage 12 totals were nearly equal. The modified reader still used 16.8% more tokens than GPT’s original at stage 14.

In a [fresh comparison with the improved conventional reference](structure/matched/README.md), GPT used 11.7% fewer charged tokens with Cohesive over 12 reviewed-start pairs. Cohesive cost more for cancelled stops (+38.1%) and less for shipment notes (−24.3%) and route summaries (−31.3%). Each task showed the same direction in all four trials. These follow-up sessions are separate from the original pilot totals.

The [stage 12 guide-only rerun](structure/matched/guide/README.md) kept SDK binaries and starters fixed. Cohesive used 41,566 charged tokens versus 49,613 for conventional C# across four fresh pairs. All eight submissions passed. All four Cohesive sessions still ran offline checks.

A [24-session follow-up](structure/infrastructure/FINDINGS.md) tested inherited C# owner lookup, paging and publication while holding the starting readers fixed. Inheriting both helper groups did not reproduce the cumulative saving.

The [starter analysis](STARTERS.md) holds the model and stage fixed across all four conditions. It traces the narrowing gap to repeated conventional rewrites and GPT’s SDK exploration.

| Starter | Matched pairs | Conventional | Cohesive | Change |
|---|---:|---:|---:|---:|
| Shared start, stage 8 | 2 | 26,064 | 15,722 | −39.7% |
| Reviewed reference, stages 9–14 | 12 | 262,222 | 172,839 | −34.1% |
| Own submission, stages 9–14 | 10 | 154,622 | 154,409 | −0.1% |

The near tie on cumulative edits masks opposite results. GPT passed all six follow-ups on both stacks and used 32.6% more tokens with Cohesive (96,299 versus 72,634). Its extra cost peaked at stage 10 (+12,825) and stage 12 (+7,239). Claude used 29.1% fewer tokens on its four matched cumulative edits (58,110 versus 81,988). Two of those conventional submissions failed, and the other two passed only in replay. Without completed conventional stages 13 and 14, we cannot compare Claude’s full chains.

| Stage | Matched pairs | Conventional | Cohesive | Change |
|---|---:|---:|---:|---:|
| 8 · Customer reference | 2 | 26,064 | 15,722 | −39.7% |
| 9 · Account manager | 4 | 45,393 | 35,634 | −21.5% |
| 10 · Facility aliases | 4 | 76,106 | 84,536 | +11.1% |
| 11 · Equipment assignments | 4 | 107,854 | 58,747 | −45.5% |
| 12 · Cancelled stops | 4 | 63,002 | 71,698 | +13.8% |
| 13 · Shipment notes | 3 | 46,129 | 27,825 | −39.7% |
| 14 · Route summary | 3 | 78,360 | 48,808 | −37.7% |

Both GPT Cohesive stage 10 runs used PreviewAsync without the reflection markers from the [previous experiment](../preview/README.md). Together they used 38,376 tokens versus 35,038 for conventional C#. Using the [same build boundary](../STAGE10.md), post-build Cohesive usage was 10,455 tokens versus 14,301 previously. The previous experiment reused different cumulative starters. One attempt per cell cannot isolate the effect of exposing Plan.

## Final applications

All seven available stage 14 submissions passed 38 checks and fresh-process readback. In the three matched final pairs, Cohesive used 313 application lines versus 1,205, a 74.0% reduction. Counts use cloc 2.08 on the submitted C# file, including application helpers and excluding SDK internals and the common contract.

| Author and starter | Conventional LOC | Cohesive LOC |
|---|---:|---:|
| GPT reviewed | [388](results/gpt-Conventional-independent-14.cs) | [103](results/gpt-Cohesive-independent-14.cs) |
| GPT own | [416](results/gpt-Conventional-cumulative-14.cs) | [102](results/gpt-Cohesive-cumulative-14.cs) |
| Claude reviewed | [401](results/claude-Conventional-independent-14.cs) | [108](results/claude-Cohesive-independent-14.cs) |
| Claude own | Blocked | [116](results/claude-Cohesive-cumulative-14.cs) |

## Failures, missing data and replay

- Claude’s conventional submissions missed the manager overflow check EV-09-2 on both stage 9 starts. Its [cumulative stage 10](results/claude-Conventional-cumulative-10.cs) retained that failure. The next cumulative edit cleared that check and later reached unsupported instrumentation.
- Claude’s [reviewed conventional stage 10](results/claude-Conventional-independent-10.cs) supplied a string array to a params object array. PostgreSQL received a scalar where it expected an array and raised 22P02. This is a runtime outcome with no named failure credit.
- The native observer could not classify Claude’s conventional cumulative reverse queries at stages 11 and 12, which index a two-element array. GPT’s reviewed conventional stage 12 queried distinct facilities from at most two JSON change images. The [diagnostic observer](sensitivity.py) recognizes just these forms, exposes the actual reverse bound and checks the JSON shape. It passed the original 50 controls and 12 additional controls. The [three replays](sensitivity.json) kept the submissions, scoring programs and container images unchanged. The diagnostic forms were selected after inspection and never entered the primary grader.
- Claude’s conventional cumulative stage 13 hit a provider limit after three recorded usage updates. The file was unchanged and no receipt was sealed. The last update showed 10,504 charged tokens, excluded from paired costs. No retry ran. Stage 14 had no predecessor and was skipped. The remaining eligible Claude stage 14 sessions ran after the provider reset. The unpaired Cohesive submissions at stages 13 and 14 both passed, costing 9,363 and 19,435. Across all graded work Cohesive passed 26/26 using 371,768 tokens. Conventional passed 17/24 before replay and 20/24 after replay using 442,908 tokens.
- A controller logged a connection reset during GPT’s reviewed conventional stage 10. It returned a completed stop with reconciled usage, a sealed source and passing readback. It was counted once.

## Provenance

[Preparation](README.md) and [calibration](calibration.json) covered all 14 packets. GPT and Claude used the same models, controller versions, business requirements, schemas and time and token limits as the [preceding full cohort](../names/manifest.json). The public starter uses [SDK a11db86d](https://github.com/cohesivesystems/cohesive/commit/a11db86d17c73beb7da4b30c508e8a08abdb6379) and the stage 10 preview guide. The [qualified native scorer](../../qualified-current.json) ran separately after receipt sealing. Raw prompts and tool logs remain private. No Gemini sessions contributed to these figures.
