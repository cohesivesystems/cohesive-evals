# Does starter structure explain GPT’s authoring costs?

**GPT converged on separate lookups and reusable visits. Starting there reduced output tokens more consistently than total tokens.** Across six C# pairs, separate lookups saved 3.4% of charged tokens. Across two Cohesive pairs, the reusable fragment saved 13.0%. The direction reversed between trials for three of the four comparisons.

| Starter | Attempts | Primary passes | Passes including diagnostic | Uncached input | Output | Charged | Lines added + removed |
|---|---:|---:|---:|---:|---:|---:|---:|
| C# joins | 6 | 5 | 6 | 102,852 | 38,576 | 141,428 | 1,746 |
| C# separate lookups | 6 | 4 | 5 | 106,707 | 29,898 | 136,605 | 1,635 |
| Cohesive inline | 2 | 2 | 2 | 29,584 | 4,850 | 34,434 | 89 |
| Cohesive fragment | 2 | 2 | 2 | 26,162 | 3,780 | 29,942 | 54 |

## Matched trials

Each number links to the exact submission. The final column compares summed charged tokens over both trials. All 16 sessions completed within budget.

| Task | Starter A | Starter B | Trial 1 A / B | Trial 2 A / B | B relative to A |
|---|---|---|---:|---:|---:|
| C# 10 · Facility aliases | Joins | Lookups | [15,388](results/gpt-Conventional-joins-10-1.cs) / [19,519](results/gpt-Conventional-lookups-10-1.cs) | [22,460](results/gpt-Conventional-joins-10-2.cs) / [17,259](results/gpt-Conventional-lookups-10-2.cs) | −2.8% |
| C# 12 · Cancelled stops | Joins | Lookups | [19,802](results/gpt-Conventional-joins-12-1.cs) / [13,524](results/gpt-Conventional-lookups-12-1.cs) | [22,336](results/gpt-Conventional-joins-12-2.cs) / [17,667](results/gpt-Conventional-lookups-12-2.cs) | −26.0% |
| C# 14 · Route summary | Joins | Lookups | [25,423](results/gpt-Conventional-joins-14-1.cs) / [24,109](results/gpt-Conventional-lookups-14-1.cs) | [36,019](results/gpt-Conventional-joins-14-2.cs) / [44,527](results/gpt-Conventional-lookups-14-2.cs) | +11.7% |
| Cohesive 14 · Route summary | Inline | Fragment | [14,373](results/gpt-Cohesive-inline-14-1.cs) / [16,320](results/gpt-Cohesive-fragment-14-1.cs) | [20,061](results/gpt-Cohesive-inline-14-2.cs) / [13,622](results/gpt-Cohesive-fragment-14-2.cs) | −13.0% |

### What changed in the code

**C#**. GPT split the carrier and customer joins in all six joined starts. Starting with separate lookups lowered output by 8,678 tokens (22.5%), but uncached input rose by 3,855. At stage 12 the separate version roughly halved output and reduced edits from 394 to 225 lines across both trials. At stage 14 both starters required sharing logic across two views. Line changes grew from 914 to 1,150 with lookups. In the second trial the lookup session ran 17 commands against 12, including repeated source reads, a large diff and scratch execution.

The earlier [matched sessions](../sessions.csv) showed a 29,407-token difference between reviewed and own C# starters on these three stages (67,405 versus 37,998). Holding all other starter code fixed here saved only 2,412 tokens per three-stage set on average. That weakens the hypothesis that repeatedly splitting these joins alone explained the original gap. The earlier chains carried other changes across stages. Two repeats cannot isolate their effects or estimate a stable percentage.

**Cohesive**. Both inline starts extracted a Visits helper and both fragment starts reused it. Starting with the helper reduced edits in each trial, from 44 to 27 lines and from 45 to 27. Output fell 22.1% overall. The first trial spent more input reading and checking the solution, which outweighed that trial’s smaller output. The fragment is worth keeping as a reuse example. The evidence for lower total usage is weaker.

### Correctness and sensitivity

- The stage 10 lookup submission in trial 1 passed a string array directly to a params object array in the alias query. PostgreSQL rejected the scalar as a malformed array (22P02). This runtime error remains ungraded on the named checks.
- The frozen observer could not classify the stage 12 joins submission in trial 1 or the lookups submission in trial 2. Both used a bounded existence query over paired change images with different projected column names and join orders. An [exploratory observer](diagnostic.py) accepts just those additional SQL forms with equal arrays of one or two keys. It passed 50 original and 10 additional controls. Both unchanged submissions passed [31 checks and readback](diagnostic.json). Primary grades remain unsupported.
- Restricting C# to the three pairs with two primary passes gives 83,902 tokens for joins and 85,895 for lookups. Including diagnostic passes gives five pairs and 126,040 versus 117,086. This sensitivity to which tasks qualify argues against declaring a general winner.
- The second stage 14 joins session used shell-based edits without the file-change marker required by the build split. Its split is missing. All totals include its full usage.

**Recommendation.** Retain both qualified C# shapes for future sensitivity checks. Keep the reusable Cohesive fragment. For the next causal comparison, hold the reader strategy constant and vary the rest of the inherited infrastructure, especially owner lookup, paging and publication helpers. Keep cumulative and reviewed results separate.

## Design and verification

We tested two explanations from the [starter analysis](../STARTERS.md). All 16 GPT sessions used fresh contexts and reviewed sources from the preceding stage. No session inherited another trial’s answer. These are within-stack comparisons. Only stage 14 ran on both stacks.

- **Conventional C#, stages 10, 12 and 14.** Either retain the reviewed carrier and customer joins or replace those two joins with [separate keyed reads](lookups.cs.txt). The lookup version uses the existing bounded reader, preserves matched IDs for downstream reads and skips empty key sets. The stage 10 starter retains the equipment joins. The rest of each starter is unchanged.
- **Cohesive, stage 14.** Keep the reviewed Visits helper or move its body to the call site. Both variants start with the same tables, bindings and public plan. The new route view needs the same visit rules.

The [schedule](manifest.json) uses seed 166300 to order pairs and reverses the launch order within each pair on the second trial. Up to four sessions ran concurrently. Launch order does not imply completion order. The only packet change within a pair was Search.cs. The [parent manifest](../manifest.json) fixes GPT, controller settings, prompt, project, SDK feed, guide, contracts and schema. Budgets were 60,000 charged tokens and 45 minutes per session.

Before dispatch all eight sources passed the preceding stage’s isolated PostgreSQL and MongoDB checks and fresh-process readback. The stage 9, 11 and 13 suites contain 22, 28 and 34 checks respectively. After dispatch we matched each receipt against its starter and submission hashes, actual prompt, model, controller binary, feed and project files. The native scorer used the same images and scoring program as the [calibrated references](../calibration.json). Authors had no access to the scorer or fixtures.

[Session records](results/results.json) include all attempts. Charged tokens are uncached input plus output. Added and removed lines include formatting and moved code. The [build split](../../stage10.py) uses the first usage report following a successful explicit build of edited source. Counts describe authoring effort. They do not measure database performance.

### Reproduction

From the repository root with the [public-plan qualification](../README.md) output in MATRIX, regenerate the eight sources in an unused directory. The generator validates the qualification, schedule and hashes. The archive test requires no database or model access.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
PYTHONPATH=. python3.13 "$study/controls.py" "$MATRIX" "$OUTPUT"
python3.13 -m unittest discover -s tests -p 'test_load_search_evolution.py'
```

To repeat the offline diagnostic in a private staged driver environment, use [diagnostic.py](diagnostic.py) with the study run directory and qualification matrix. Keep the original locked packets, receipts and grades available locally. The archived results exclude prompts, transcripts and raw tool logs.
