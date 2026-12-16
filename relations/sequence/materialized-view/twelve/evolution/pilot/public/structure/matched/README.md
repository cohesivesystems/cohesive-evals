# GPT authoring from reviewed starters with page keys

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
python3.13 "$study/matched/matched.py" "$MATRIX" "$OUTPUT"
```
