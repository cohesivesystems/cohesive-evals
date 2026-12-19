# Passing relationship keys from the current page

**Passing keys from the page closed 78.8% of the observed token gap.** Across 16 matched triples it saved 90,790 charged tokens relative to the reviewed reader, with savings in 15 triples. It still cost 10.9% more than GPT’s own reader overall and was cheaper than that reader in only five triples. All three variants are conventional C# authored by GPT.

| Task | GPT reader | Reviewed reader | Reviewed with keys | Savings vs reviewed | Remaining vs GPT |
|---|---:|---:|---:|---:|---:|
| Cancelled stops (12) | 76,829 | 109,612 | 76,573 | 33,039 | −256 |
| Route summary (14) | 146,245 | 228,627 | 170,876 | 57,751 | +24,631 |
| Both | 223,074 | 338,239 | 247,449 | 90,790 | +24,375 |

Each stage totals eight sessions per reader. The fraction closed divides the savings by the original 115,165-token difference in this same cohort. Charged tokens include uncached input and output for every attempt.

**The extra helper rewrites disappeared.** All 16 authors given the reviewed reader changed or removed both original calls. All 16 given page keys retained both helper names and argument expressions. The check normalizes whitespace and permits a different receiver. Compare the [reviewed start after editing](results/gpt-Conventional-reviewed_base-12-1.cs#L345) with the [page-key start after editing](results/gpt-Conventional-keys_base-12-1.cs#L362). The generator holds the initial projection fixed. Authors could edit it freely.

| Stage and reader | Primary passes | Uncached input | Output | Lines added + removed |
|---|---:|---:|---:|---:|
| 12 GPT | 7/8 | 70,686 | 6,143 | 136 |
| 12 reviewed | 8/8 | 88,936 | 20,676 | 761 |
| 12 with keys | 8/8 | 70,351 | 6,222 | 132 |
| 14 GPT | 8/8 | 111,512 | 34,733 | 1,543 |
| 14 reviewed | 8/8 | 177,603 | 51,024 | 2,230 |
| 14 with keys | 8/8 | 132,949 | 37,927 | 1,286 |

**Stage 12 reached similar totals, with different costs across sessions.** The key variant beat GPT in only two of eight triples. In the second base trial, GPT had 13,817 uncached opening tokens versus 3,705 with keys. Subtracting each session’s first reported uncached input leaves the key variant 2,688 tokens above GPT at stage 12 and 16,439 above at stage 14. This sensitivity check cannot eliminate all caching effects.

**Stage 14 still varies substantially.** The key variant beat the reviewed reader in all eight triples. One [second-trial implementation](results/gpt-Conventional-keys_owners-14-2.cs#L253) extracted a shared view and moved the visit reader onto it. It used 13 commands and 33,432 charged tokens versus six commands and 14,727 tokens with the [GPT starter](results/gpt-Conventional-gpt_owners-14-2.cs). This pair contributed 18,705 of the 24,631 residual tokens. The page-key arm had fewer edited lines overall, yet used 21,437 more uncached input tokens at this stage.

| Trial | GPT | Reviewed | With keys | Savings vs reviewed | Remaining vs GPT |
|---|---:|---:|---:|---:|---:|
| First | 115,768 | 173,730 | 109,027 | 64,703 | −6,741 |
| Reversed | 107,306 | 164,509 | 138,422 | 26,087 | +31,116 |

The savings over the reviewed reader repeated. The ordering against GPT reversed. The treatment also simplifies two SQL queries and adds the primary equipment column to the root read, so it cannot isolate parameter passing from the removal of redundant joins.

## Verification

All [48 submissions](results/results.json) completed under the same 60,000-token and 45-minute limits. The frozen scorer passed 47 with fresh-process readback. One [stage 12 submission](results/gpt-Conventional-gpt_publication-12-2.cs#L128) used a customer join and an existence check over at most two alias images. The observer could not classify it. Customer IDs are unique and the existence check cannot multiply the input rows.

A [separate replay](replay_keys.py) recognized just that query with validated before and after pairs. The native controls and additional positive and negative cases passed. The [unchanged submission](pair_replay.json) passed all 31 checks and readback. Its primary grade remains unsupported. Restricting to the 15 triples with three primary passes gives 211,807 tokens for GPT, 326,356 for reviewed and 237,011 with keys. Four sessions lacked an identifiable edited-build boundary. Their full usage remains included.

The archive contains submissions and numerical evidence. Prompts, transcripts, tool logs and hidden fixtures stay local.

## What changed

The [component study](../swaps/README.md) found that all eight stage 12 authors given the reviewed reader rewrote how visit and equipment helpers got their keys. This comparison changes that part of the starter while keeping the helper methods and document projection.

The reviewed reader already knows the matched customer ID for a load. The modified reader passes that value, including null for a missing customer, through ReadVisits into Visits. It adds equipment_id to the existing load query and passes the non-null primary equipment IDs into Units. This lets the helpers read stops and assignments directly. The assignment query retains the 100-row cap and one overflow probe. The union of primary and assigned equipment keys, alias lookup, stop ordering and projection stay intact.

## Local qualification

Each of the 24 distinct starters passed the preceding stage's checks and fresh-process readback. Stage 12 starts from stage 11 (28 checks), and stage 14 from stage 13 (34 checks). The [generator](page_keys.py) verifies the hashes of both baseline sources and checks byte equality from the document projection through storage for each modified reader.

A separate [completed-reference check](target_check.py) applies the same edits to the reviewed solutions for the actual tasks. RouteSearch passes its own matched customer IDs without consulting the main document. The [results](target.json) cover all 31 cancelled-stop checks and 38 route-summary checks with readback. These are functional checks. They cannot measure model authoring cost.

## Matched comparison

The [schedule](manifest.json) groups three readers within each stage, repeat and choice of owner and publication code. GPT and reviewed use the exact corresponding sources from the previous study. Keys changes only the reviewed reader. Stage 10 predates the equipment assignment helpers. Each trial includes all four combinations of GPT and reviewed owner and publication code. The second trial reverses the reader order within each triple.

With two repeats per setting this is exploratory and does not establish statistical equivalence.

## Reproduction

Use the public-plan qualification output as MATRIX and an unused directory as OUTPUT. From the repository root, regenerate the controls without model calls.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study:$study/infrastructure:$study/swaps"
python3.13 "$study/page-keys/page_keys.py" "$MATRIX" "$OUTPUT"
python3.13 "$study/page-keys/comparison.py" --starters "$OUTPUT"
python3.13 -m unittest discover -s tests -p 'test*load_search*.py'
```

For completed-reference checks use the [staged pilot driver](../../README.md) with the same additional module paths, and run target_check.py with the locked packet directory, qualification matrix and a new output directory. Keep those outputs separate from author submissions.
