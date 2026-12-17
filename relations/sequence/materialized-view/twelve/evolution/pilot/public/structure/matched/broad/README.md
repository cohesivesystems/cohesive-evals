# Load Search across seven reviewed starts

**GPT used 22.0% fewer charged tokens with Cohesive across 28 matched pairs.** Cohesive cost less in 23 pairs and in all four seven-task trials. Route search contributed 50,583 of the 101,889 tokens saved. Excluding that task, the reduction was 14.2%. Facility aliases and cancelled stops were close to parity.

The [cumulative follow-up](../chains/README.md) used the same starting code for stage 8 and each arm’s own submitted code thereafter. The direction reversed across the full chains.

| Stage | Conventional C# | Cohesive | Change | Cohesive cheaper | Lines edited C# / Cohesive |
|---|---:|---:|---:|---:|---:|
| 8 Customer reference | 49,960 | 38,706 | −22.5% | 4/4 | 363 / 22 |
| 9 Account manager | 65,612 | 43,109 | −34.3% | 4/4 | 506 / 40 |
| 10 Customer facility names | 65,126 | 64,981 | −0.2% | 3/4 | 642 / 46 |
| 11 Additional equipment | 84,415 | 74,643 | −11.6% | 3/4 | 764 / 38 |
| 12 Cancelled stops | 44,513 | 43,599 | −2.1% | 3/4 | 191 / 8 |
| 13 Shipment-owned notes | 51,405 | 44,687 | −13.1% | 2/4 | 236 / 8 |
| 14 Route search | 101,582 | 50,999 | −49.8% | 4/4 | 1,127 / 100 |
| Total | 462,613 | 360,724 | −22.0% | 23/28 | 3,829 / 262 |

Each stage sums four fresh attempts per arm. Charges include every [scheduled submission](results/results.json), including all exceptions below. Uncached input fell from 361,875 to 317,517 and output from 100,738 to 43,207. Command counts were similar at 156 and 159. Edits count additions and deletions, including formatting and moves. Four sessions lack an edited-build boundary and retain their full usage.

| Trial | Conventional C# | Cohesive |
|---|---:|---:|
| 1 | 122,610 | 91,993 |
| 2 | 121,518 | 93,476 |
| 3 | 111,830 | 86,396 |
| 4 | 106,655 | 88,859 |

All four Cohesive route submissions reused the visit projection in both views. Compare the [first Cohesive submission](results/gpt-Cohesive-matched-14-1.cs#L36) with the [conventional submission](results/gpt-Conventional-matched-14-1.cs). Stage 14 finished at 105–106 versus 403–431 code lines respectively, measured by cloc on Search.cs. At stage 10, Cohesive saved 8,402 output tokens but used 8,257 more uncached input tokens, leaving only 145 tokens between arms.

## Did clearer registration help?

The [revised guide](https://github.com/cohesivesystems/cohesive/blob/b0005475f8ab2c5895efa2d333c126c49f2bfa23/src/Cohesive.Relations/rooted-view.md#verify-a-compiled-relation-offline) explains that each Add call registers an entire physical table. Supply multiple rows in one call or pass an array. Register an empty table only when it has no sample rows.

All four stage 12 Cohesive sessions ran an offline check successfully on their first command, versus two of four in the [previous guide run](../guide/README.md). One [stage 12 session](verification.json) still searched XML before building. No duplicate key errors appeared in the [command summaries](diagnostics.json). Across all seven tasks, 27 of 28 Cohesive sessions had a successful first command containing dotnet run. The last route trial initially omitted the Carrier sample table, then succeeded. No conventional session issued a dotnet run command. These are shell exit codes, not independent proof of what each check asserted.

Stage 12 Cohesive charges rose from 41,566 to 43,599 while conventional charges fell from 49,613 to 44,513. The improved first-run result did not translate into another cost reduction. Cohorts ran at different times. These four repetitions cannot isolate the effect of the wording change.

## Primary grades and separate replays

| Arm | Primary passes | Fixture timeout | Unsupported observations | Passed including replays |
|---|---:|---:|---:|---:|
| Conventional C# | 25/28 | 0 | 3 | 28/28 |
| Cohesive | 27/28 | 1 | 0 | 28/28 |

No named behavioral check failed. Every successful grade includes fresh-process readback. All four replays used the original submitted bytes. None required another author call.

- [Cohesive stage 12 trial 1](setup_check.json) timed out during the scorer’s first MongoDB fixture insert. The [unchanged grader](setup_check.py) passed all 31 checks in fresh containers.
- [Conventional stage 10 trial 4](values_check.json) used two fixed pairs from a flattened array. The [diagnostic](values_check.py) verifies the precise bounded query and accepts only two or four key values. All 25 checks passed.
- Conventional stage 12 [trial 2](alias_2.json) and [trial 4](alias_4.json) ordered by the projected alias of the cursor column. Trial 4 put the cursor inside a subquery. The [diagnostic observer](alias_check.py) recognizes only those exact equivalent forms before applying the original array and page checks. Both passed all 31 checks.

Each diagnostic observer passed 58 controls including invalid key and bound cases. The original scorer and grades remain unchanged. Restricting to the 24 pairs with two primary passes gives 414,916 versus 312,994 tokens (−24.6%). Subtracting the first uncached input count per session across all 28 pairs gives 370,909 versus 277,816 (−25.1%). This sensitivity check cannot remove all cache effects.

## Design and reproduction

The [schedule](manifest.json) alternates the first arm per stage, shuffles task blocks, and uses independent reviewed starts. Every session used GPT with the original 60,000-token and 45-minute limits. All 56 dispatches were checked against the sealed prompts, feeds, contracts and regenerated starters. SDK binaries remain at a11db86d. The private scorer, prompts, fixtures, and tool logs stay local.

The conventional starters for 8 and 9 are unchanged. Stage 10 uses the earlier separate lookups. Stage 11 also passes matched customer keys to the visit helper. Stages 12–14 use the [previously qualified page keys](../README.md) for both visits and equipment. The five modified starters passed the prior-stage suite and restart checks. Unchanged inputs match the qualified references. This comparison covers one model editing reviewed code. It does not estimate effort on cumulative chains.

From the repository root, run the first four commands to check the archive. The final command regenerates all starters from the public-plan qualification matrix, locked pilot inputs and SDK documentation checkout at b0005475, writing to a new directory.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study:$study/page-keys:$study/matched:$study/infrastructure"
python3.13 "$study/matched/broad/summary.py"
python3.13 -m unittest discover -s tests -p 'test*load_search*.py'
python3.13 "$study/matched/broad/broad.py" "$MATRIX" "$LOCKED" "$SDK" "$OUTPUT"
```

With the private staged driver environment, run diagnostics.py with the live session directory and an output path. The three replay scripts take the private run directory and qualification matrix. They do not dispatch model calls.
