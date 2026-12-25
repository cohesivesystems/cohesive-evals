# GPT extending its own Load Search code

**Cohesive used 16.2% more charged tokens across 28 cumulative pairs.** With [reviewed starters](../broad/README.md) it had used 22.0% fewer. Conventional C# cost less in 17 of 28 task pairs and three of four complete chains. In the other chain, Cohesive saved 17 tokens.

| Stage | Conventional C# | Cohesive | Change | Cohesive cheaper | Edited lines C# / Cohesive |
|---|---:|---:|---:|---:|---:|
| 8 Customer reference | 45,404 | 39,528 | −12.9% | 3/4 | 453 / 22 |
| 9 Account manager | 29,741 | 41,765 | +40.4% | 0/4 | 74 / 30 |
| 10 Customer facility names | 43,007 | 72,095 | +67.6% | 0/4 | 267 / 80 |
| 11 Additional equipment | 43,021 | 64,664 | +50.3% | 1/4 | 157 / 29 |
| 12 Cancelled stops | 38,943 | 55,888 | +43.5% | 1/4 | 67 / 8 |
| 13 Shipment-owned notes | 45,965 | 43,938 | −4.4% | 3/4 | 123 / 8 |
| 14 Route search | 84,435 | 66,279 | −21.5% | 3/4 | 956 / 210 |
| Total | 330,516 | 384,157 | +16.2% | 11/28 | 2,097 / 387 |

All [56 sessions](results/results.json) completed. Charged tokens include uncached input plus output for every attempt. Edits count additions and deletions including moves. Stage 8 is a fresh start in both cohorts. **Counting only the 48 sessions that inherited model-written code**, conventional C# used 285,112 tokens and Cohesive 344,629 (+20.9%). Cohesive was cheaper in 8 of those 24 pairs.

| Trial | Conventional tokens | Cohesive tokens | Final conventional LOC | Final Cohesive LOC |
|---|---:|---:|---:|---:|
| 1 | 82,328 | 82,311 | 418 | 106 |
| 2 | 80,906 | 102,027 | 455 | 109 |
| 3 | 88,089 | 101,948 | 419 | 103 |
| 4 | 79,193 | 97,871 | 410 | 102 |

Final LOC measures Search.cs with cloc. The independent units for end-to-end comparisons are four paired chains. Repeated stages within a chain share code and are correlated.

## Why the result changed

**Conventional effort fell more than Cohesive effort rose.** Across the same tasks, conventional charges fell 28.6% from 462,613 to 330,516. Cohesive charges rose 6.5% from 360,724 to 384,157. The conventional decline accounts for 85% of the swing in the aggregate difference. These are separate cohorts, so the comparison cannot isolate the effect of starter structure from run variation.

- **Account managers.** All four conventional stage 8 submissions already fetched carriers and customers separately. In [trial 1](results/gpt-Conventional-cumulative-8-1.cs#L220), the next author extended the [existing customer lookup](results/gpt-Conventional-cumulative-9-1.cs) to include managers. Conventional edits fell from 506 with reviewed starters to 74 across the four cumulative attempts. The reviewed stage 9 starter still used joins.
- **Aliases and equipment.** Stages 10 and 11 together cost 50,731 extra tokens on Cohesive. Of those, 44,452 were uncached input. Cohesive used 61 commands versus 33 for conventional C#. Both arms passed all 16 primary grades here.
- **Cancelled stops.** Opening cache variation matters. Subtracting the first reported uncached input from each attempt reduces the stage 12 difference from 16,945 tokens to 117. On all tasks combined that adjustment leaves Cohesive 12.0% higher (287,041 versus 256,220). This sensitivity check cannot remove every cache effect.
- **Route search.** Cohesive still cost less on the second view. Compare [Cohesive trial 2](results/gpt-Cohesive-cumulative-14-2.cs) with [conventional trial 2](results/gpt-Conventional-cumulative-14-2.cs). The 21.5% cumulative saving was smaller than the 49.8% reviewed-start saving.

Aggregate uncached input was 277,281 for conventional and 337,573 for Cohesive. Output was 53,235 and 46,584 respectively. The smaller Cohesive edit volume therefore saved only 6,651 output tokens against an extra 60,292 uncached input tokens. There were 128 versus 169 shell commands. The [command audit](diagnostics.json) found commands containing dotnet run in 27 of 28 Cohesive sessions versus one conventional session. First commands succeeded in 24 of those 27 Cohesive sessions. No duplicate registration errors were observed. These markers describe observed verification activity. They do not measure test coverage or its causal cost.

See the [stage 10 and 11 investigation](trace.md) for the breakdown by build, SDK search and offline verification.

## Correctness and lineage

The frozen scorer passed 28/28 Cohesive and 25/28 conventional submissions. No named check failed. One conventional chain introduced a bounded JSON lookup for active customer and facility pairs at [stage 12](results/gpt-Conventional-cumulative-12-1.cs#L123). The observer could not classify it, and the same query persisted through stages 13 and 14. Those are three unsupported grades from one inherited query.

The [diagnostic observer](inherited.py) accepts only the exact lookup with one or two valid change images and the submitted JSON fields. It passed 58 controls. The unedited submissions then passed [31 checks](alias12.json), [34 checks](alias13.json) and [38 checks](alias14.json), including fresh-process readback for each. All original classifications remain in the archive. Restricting the comparison to the 25 pairs with two primary passes yields 286,807 versus 346,107 tokens (+20.7%).

Each trial started with the same reviewed stage 7 source per arm as in the broad comparison. The [schedule](manifest.json) interleaves arms and alternates first-arm order. Each session had a fresh context, 60,000 charged tokens and 45 minutes. Only the sealed Search.cs was carried forward. All 48 handoffs matched the corresponding source hash. No grade, repair, transcript, or reviewed replacement was passed forward. All prompts, feed files, SDK guide, model settings and scorer were checked against the prior study. Three sessions lacked an identifiable edited-build boundary. Their full usage is counted.

## Reproduction

From the repository root, validate the schedules and source hashes and recompute the totals without model calls.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study:$study/page-keys:$study/matched:$study/matched/broad:$study/infrastructure"
python3.13 "$study/matched/chains/compare_chains.py"
python3.13 -m unittest discover -s tests -p 'test*load_search*.py'
```

In the staged pilot environment, regenerate command counts using the broad study’s diagnostics.py with LIVE, OUTPUT and --study pointing to this archive. Replay the observation using inherited.py with the private run directory, qualification matrix and stage numbers 12 13 14. Raw logs, prompts and fixtures stay local.
