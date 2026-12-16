# GPT authoring from reviewed starters with page keys

**Cohesive used 11.7% fewer charged tokens across 12 matched pairs.** The direction depended on the task and repeated four times out of four for each one. The improved conventional reader was cheaper for cancelled stops. Cohesive was cheaper for shipment notes and route summaries. Across all three tasks together, Cohesive cost less in every trial.

| Task | Conventional C# | Cohesive | Cohesive change | Cohesive cheaper | Edited lines C# / Cohesive |
|---|---:|---:|---:|---:|---:|
| Cancelled stops | 48,086 | 66,383 | +38.1% | 0/4 | 202 / 8 |
| Shipment notes | 57,058 | 43,192 | −24.3% | 4/4 | 188 / 8 |
| Route summary | 85,641 | 58,845 | −31.3% | 4/4 | 1,117 / 108 |
| All | 190,785 | 168,420 | −11.7% | 8/12 | 1,507 / 124 |

All [24 sessions](results/results.json) completed. Totals include all grades. The difference came mostly from output, which fell from 35,937 tokens to 17,337. Uncached input was similar at 154,848 and 151,083 respectively. Edits count additions plus deletions, including moved lines. The two arms ran 79 and 82 commands respectively.

## What GPT changed

- **Cancelled stops.** Every Cohesive submission made the [same single-line filter edit](results/gpt-Cohesive-matched-12-1.cs#L75). Yet GPT used 33 commands in this arm versus 17 for conventional C#. Local tool logs show temporary offline checks in all four Cohesive sessions. None of the conventional sessions ran a temporary program. Cohesive used 19,923 more uncached input tokens and 1,626 fewer output tokens. The [stage 12 verification analysis](VERIFICATION.md) attributes 9,035 extra charged tokens to the period through the first edited build and 9,262 to the period afterward. In a separate [guide-only rerun](guide/README.md), Cohesive used 16.2% fewer tokens than conventional C#.
- **Shipment notes.** All four Cohesive submissions [moved the notes relationship](results/gpt-Cohesive-matched-13-1.cs#L43) from loads to shipments with one line changed. Conventional edits ranged from 41 to 52 lines. Both arms passed every trial.
- **Route summary.** Cohesive submissions ended at 103–108 LOC versus 415–426 for conventional C#. For example, the [first Cohesive submission](results/gpt-Cohesive-matched-14-1.cs#L108) reused the visit projection in the second view. Compare the [first conventional submission](results/gpt-Conventional-matched-14-1.cs). Both arms passed every trial.

## Correctness and sensitivity

The frozen grader passed 12/12 Cohesive and 11/12 conventional submissions with fresh-process readback. The remaining conventional [alias lookup](results/gpt-Conventional-matched-12-4.cs#L323) used aligned customer and facility arrays. The observer could not classify its DISTINCT existence query. The [diagnostic observer](array_replay.py) recognizes only that query with one or two complete pairs. It passed 58 native controls and additional acceptance and rejection cases. The [unchanged submission](pair_replay.json) then passed all 31 checks and readback. Its primary grade remains unsupported.

Restricting the comparison to the 11 pairs with two primary passes gives 180,646 versus 149,457 tokens (−17.3%). Removing the first reported uncached input from every session gives 164,101 versus 123,124 (−25.0%) across all 12 pairs. At stage 14 each conventional session started with only 19 uncached tokens versus 4,002 for Cohesive. The adjustment preserves the direction in each pair but cannot eliminate all cache effects. Five sessions lacked a recognizable edited-build boundary. Their usage is included in full.

The archive omits raw prompts, transcripts, command logs and private fixtures. The aggregate comparison runs directly from the archived records.

## Starting code

This comparison asks whether Cohesive reduces authoring effort after the [page-key study](../page-keys/README.md) identified avoidable work in conventional C#. The starting point is the complete reviewed reference for the previous stage in each arm. No generated submission is carried forward.

The conventional arm uses separate carrier and customer lookups, reads equipment IDs on the root page and passes matched customer and primary equipment keys to the visit and equipment helpers. The document mapping, ownership, paging and publication code stay as reviewed. The Cohesive reference is unchanged. The SDK, guide, provider settings, task descriptions, execution limits and scorer come from the [public-plan pilot](../../manifest.json).

| Task | Prior checks passed per arm | Conventional starter LOC | Cohesive starter LOC |
|---|---:|---:|---:|
| 12 Cancelled stops | 28 | 355 | 85 |
| 13 Shipment notes | 31 | 356 | 85 |
| 14 Route summary | 34 | 363 | 85 |

All six starters also passed fresh-process readback. LOC counts use cloc 2.08 on Search.cs only. These checks establish the starting behavior, not task completion.

## Comparison plan

The [schedule](manifest.json) pairs arms by stage and trial. Four trials cover all three tasks after both helpers become available. The first arm alternates at each stage and the task order is shuffled each trial. Each new GPT session has 60,000 charged tokens and 45 minutes. The scorer and fixtures stay outside the author workspace.

Compare summed uncached input plus output in the 12 matched pairs, with conventional C# as the denominator. Report each task, pair directions, correctness, changed lines and the sensitivity to removing the first reported uncached input. Keep unsuccessful submissions in the primary totals. Report fully passing pairs separately if grades differ. The comparison covers reviewed starts with one model and cannot establish performance on cumulative work or other models.

## Regenerating starters

From the repository root, set MATRIX to the public-plan qualification directory and OUTPUT to an unused directory. This command verifies the schedule and source hashes without model calls.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study:$study/page-keys"
python3.13 "$study/matched/compare.py"
python3.13 "$study/matched/matched.py" "$MATRIX" "$OUTPUT"
```
