# Load Search component swaps on GPT’s own code

**The forward reader and document projection explain the largest, most consistent part of the difference.** Across 24 matched comparisons, replacing this block increased charged tokens from 339,709 to 435,399 (+28.2%). The reviewed version cost more in 19 pairs, including all eight at stage 14. Each of the two trials showed an increase overall.

This narrows the [earlier hypothesis](../infrastructure/FINDINGS.md). There is evidence that components interact, but the complete GPT starter did not always win. For stage 10, replacing only the reader was cheaper in both trials. The choice of reader mattered most when the task added a second view.

## Start with the unchanged application

The table sums six fresh sessions per condition, two each at stages 10, 12 and 14. Each row identifies the blocks taken from the reviewed implementation. All other blocks stay in the GPT starter. Charged tokens equal uncached input plus output. Edits include moved lines and formatting.

| Reviewed blocks substituted | Primary passes | Uncached input | Output | Charged | vs original | Edits |
|---|---:|---:|---:|---:|---:|---:|
| None | 6/6 | 58,776 | 12,001 | 70,777 | — | 422 |
| Reader | 6/6 | 74,398 | 21,521 | 95,919 | +35.5% | 726 |
| Owners | 6/6 | 79,131 | 12,085 | 91,216 | +28.9% | 436 |
| Publication | 5/6 | 81,429 | 14,462 | 95,891 | +35.5% | 497 |
| Reader and owners | 6/6 | 89,761 | 25,273 | 115,034 | +62.5% | 859 |
| Reader and publication | 6/6 | 85,081 | 25,050 | 110,131 | +55.6% | 970 |
| Owners and publication | 5/6 | 66,606 | 15,219 | 81,825 | +15.6% | 626 |
| All three | 6/6 | 87,618 | 26,697 | 114,315 | +61.5% | 880 |

## Does a swap still matter when the other blocks change?

Within each stage and trial, each block can be swapped with the other two blocks in four possible configurations. The percentages below compare summed charges for the reviewed and GPT versions of that block across these configurations. The counts show how often the reviewed version cost more. The three columns share sessions.

| Task | Reader and projection | Owner lookup and paging | Publication |
|---|---:|---:|---:|
| 10 · Facility aliases | +10.3% (6/8) | +14.5% (5/8) | +13.7% (5/8) |
| 12 · Cancelled stops | +16.5% (5/8) | +17.5% (4/8) | −2.3% (3/8) |
| 14 · Route summary | +48.5% (8/8) | −0.6% (4/8) | +10.5% (4/8) |
| Combined | +28.2% (19/24) | +8.0% (13/24) | +7.8% (14/24) |

**The two helper groups interacted.** With GPT’s reader, swapping owners alone added 20,439 tokens and publication alone added 25,114. Swapping both together added only 11,048. With the reviewed reader, the two individual increases were 19,115 and 14,212, while the joint increase was 18,396. Across both reader settings the joint change averaged 4,120 tokens less per comparison than adding the individual effects would predict. This difference was negative in eight of twelve comparisons. Two trials per task leave considerable uncertainty about the size of that interaction.

**Stage 14 accounts for 69,737 of the 95,690 additional reader tokens.** The [unchanged start](results/gpt-Conventional-original-14-1.cs#L336) yielded a common load, customer, stop and alias path with a route-only branch. With the [reviewed reader](results/gpt-Conventional-reader-14-1.cs#L369), GPT also reworked how load keys reach the visit and equipment helpers. Holding both other blocks at their GPT versions, the two original attempts cost 12,087 and 14,303 tokens, versus 27,613 and 24,688 after the reader swap. All 16 stage 14 submissions passed.

**Stage 12 shows what the extra editing bought.** The reviewed visit and equipment helpers start with owner IDs and use joins to recover relationships. All eight submissions with this reader changed both calls to pass page data or derived keys. See [equipment](results/gpt-Conventional-reader-12-1.cs#L292) and [visits](results/gpt-Conventional-reader-12-1.cs#L348). The original reader already used those keys. The cancelled-stop change took 819 edited lines and 20,461 output tokens across the eight reviewed-reader attempts versus 150 lines and 6,659 output tokens across the other eight. All passed. This extra restructuring was discretionary.

Across the full study, swapping readers increased total starting LOC by only 3.5% (7,892 to 8,172), while changed lines rose from 1,981 to 3,435 and output from 53,767 to 98,541. The [previous join experiment](../README.md) swapped only carrier and customer acquisition. The wider reader swap also changes related reads, correlation, helper boundaries and projection. It cannot assign the effect to any one of these.

## Checks and limitations

- **Correctness.** All 48 attempts completed. The frozen grader passed 46 with fresh-process readback. Both runtime failures were at stage 10. A string array expanded into a params object array, leading to PostgreSQL 22P02. This affected [forward](results/gpt-Conventional-publication-10-1.cs#L311) and [reverse](results/gpt-Conventional-publication-10-1.cs#L194) reads in one submission and [reverse lookup](results/gpt-Conventional-owners_publication-10-2.cs#L201) in another. The [diagnostic](array_check.py) boxed those arguments in disposable copies. Both [edited copies](array_check.json) passed all 25 checks and readback. Neither changed grade enters the study.
- **Success selection.** Among 22 reader pairs with two primary passes, the increase was 27.2% (314,954 to 400,560). At stage 10 alone it fell to 0.7%. Include failures in the main effort comparison.
- **Caching.** The first reported uncached input varied from 19 to 13,817 tokens. Subtracting that input from each attempt as a sensitivity check leaves a 42.9% reader increase (256,637 to 366,791). This adjustment does not remove all cache effects. Three stage 14 sessions lacked a qualifying edited-build marker. Their build splits are null and their total usage is included.
- **Scope.** This is one GPT model, two repeats per condition and three tasks. These data do not measure runtime performance, other authors or Cohesive’s relative cost. The direction of the owner effect reversed across trials. A single percentage cannot characterize all three tasks.

The next informative comparison would keep the reviewed helper structure and projection while feeding the visit and equipment helpers the keys already available on the page. That would test the repeated rewrite directly.

## How the test works

Each session starts in the same single Search class from GPT's own earlier chain. The original conditions use the exact sealed answers from [stage 9](../../results/gpt-Conventional-cumulative-9.cs), [stage 11](../../results/gpt-Conventional-cumulative-11.cs) and [stage 13](../../results/gpt-Conventional-cumulative-13.cs). Each donor had passed the preceding task. These are fresh sessions with no conversation history or previous grade. The [earlier study](../infrastructure/FINDINGS.md) started from the reviewed generic store and kept the reviewed forward reader fixed.

The [generator](swaps.py) takes three blocks from the [reviewed separate-lookup control](../infrastructure/README.md), including its aligned reverse paging parameters. Each condition name lists the reviewed components substituted into the GPT starter. Even the three-swap condition retains the GPT class, connection and command helpers, Keys, MongoDB Names and the final document writes.

- **Reader** replaces the SQL readers, page assembly and document projection as a unit. It keeps separate carrier and customer lookups. The reviewed visits and equipment queries use joins to recover page relationships. The GPT reader passes keys from page rows. Stage 10 also differs in how primary equipment is read.
- **Owners** replaces change dispatch, reverse lookup, owner paging and related predicates. Shared alias metadata and the cancellation predicate are included when a caller needs them.
- **Publication** replaces setup, published-generation selection, GetAsync and backfill. The reviewed version resolves the generation and reads a document separately. The GPT version joins them in a single read.

All 24 distinct starters passed their preceding stage's isolated PostgreSQL and MongoDB suite and fresh-process readback before dispatch. The [manifest](manifest.json) binds each generated source to its cumulative donor, reviewed reference, checks and scorer. Its original field identifies the preceding reviewed reference hash. The donor field identifies the unchanged GPT baseline. The [parent manifest](../../manifest.json) pins the task packets, controller, model and feed. Only Search.cs changed within each stage. Limits were 60,000 charged tokens and 45 minutes per session.

Two trials crossed all eight combinations at stages 10, 12 and 14. A seeded shuffle determined launch order within stage. The repeat reversed that order. Up to four authors ran concurrently with separate workspaces and no scorer access. Each [record](results/results.json) was checked against the actual dispatch, receipt, tool usage, scoring program and container images. The archive excludes prompts, transcripts and tool logs.

## Reproduction

From the repository root use the existing public-plan qualification directory as MATRIX and an unused path as OUTPUT. The analysis needs only the archive. The generator also rebuilds the earlier reviewed controls and verifies hashes. Neither command dispatches sessions.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study:$study/infrastructure"
python3.13 "$study/swaps/interactions.py"
python3.13 "$study/swaps/swaps.py" "$MATRIX" "$OUTPUT"
python3.13 -m unittest discover -s tests -p 'test*load_search*.py'
```
