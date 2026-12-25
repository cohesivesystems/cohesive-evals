# Warehouse publication fixture discovery

[Experiment #399](https://github.com/cohesivesystems/cohesive-evals/issues/399) · [SDK #1110](https://github.com/cohesivesystems/cohesive/issues/1110) · [Previous comparison](../publication-budget-396)

## Outcome

[Ten submissions](results.csv) · [Token activity](activities.csv). Counts include all five attempts per condition. Medians use the independently passing applications, including one without tests. Production and test lines are net nonblank changes from the starter. SDK source is excluded.

| First database page | Independent | Submitted suite | Charged | Gross | Production LOC | Test LOC | Database calls excluding help |
|---|---:|---:|---:|---:|---:|---:|---:|
| Inventory | 5/5 | 4/5 | 41,026 | 721,373 | 49 | 141 | 7 |
| Overview | 4/5 | 2/5 | 41,390.5 | 685,003 | 51.5 | 122 | 4.5 |

Including the early exit changes overview medians to 41,174 charged, 682,857 gross, 50 production lines, 79 test lines and three database calls. Every independent pass reached the budget and recorded five exports with two forced search failures. Small differences in charged usage are dominated by the final update crossing the threshold. No MCP calls occurred. All eight submitted suites contained AssertExportRetries. Two failed before reaching it.

### Did the overview save work?

Only three overview sessions received it. Among these pairs the number of literal CLI database invocations excluding help went from 19 to 15. The individual changes were 8→6, 7→3 and 4→6. The same pairs each had two passing suites per condition. This is a descriptive subset selected after assignment. It cannot estimate a causal effect.

The #384 activity rule assigns response input to the preceding action and output to the current action, retaining mixed batches. Mean charged tokens per independent pass follow.

| Activity | Inventory | Overview |
|---|---:|---:|
| Database inspection | 7,183 | 3,180 |
| SDK discovery | 4,031 | 10,304 |
| Source inspection | 8,170 | 7,838 |
| Mixed | 5,847 | 8,358 |
| Editing | 6,217 | 2,878 |
| Verification | 3,081 | 1,954 |

Some database requests share a batch with unrelated commands. As a sensitivity check, counting whole batches containing the database CLI, including help, gives 30,362 vs 26,185 charged tokens across the three exposed pairs. One other overview author used a custom SQL utility. Its six .inspect batches account for 16,264 charged tokens including other commands. These estimates overlap the activity table. Never sum them with the primary categories.

Keep the overview optional. Fewer calls in two pairs did not translate to a demonstrated overall token saving. Test whether a concise entry point helps authors find the existing overview before expanding its content. Five pairs, incomplete exposure and capped usage limit inference.

### Failure diagnosis

* Overview slot 1 stopped at 9,114 charged tokens after inspection, before requesting database information. No changes or tests. The starter timed out at migration. No behavioral assertion ran.
* Overview slot 7 passed independent grading. The author built a SQL probe and omitted tests. It never requested the exported database inventory.
* Overview slot 3 and inventory slot 4 used line/α as X-Source-Version. The .NET client refused the non-ASCII header. In slot 4 the cleanup wait masked the original exception. Removing just that wait on a separate copy revealed the same error. Changing only line/α to line/a on fresh copies of both suites made both pass. No grades changed. Explicitly distinguish HTTP-safe example values from opaque scanner strings in future task instructions.

## Design

Five [pairs](order.json) of simultaneous GPT-6.2 Sol sessions, shuffled with seed 399. The [pins](pins.json) preserve the 40K uncached input plus output policy, 45 minute ceiling, controller, tools, task and inherited stores. Each pair finishes grading before the next starts.

Both conditions use the same SDK, CLI and MCP packages at 46d29bd2. Both have the same retry example and assertion. The [control patch](control.patch) replaces five lines in the private reference tests with one call. Neither arm receives the reference solution. The inventory condition lists names. The overview condition includes the same eight synthetic picking rows and columns for six related relations on page one. Explicit relation and fixture lookups are unchanged. The export digest differs because of the overview metadata. Neither the data nor tool inventory changes. Compare discovery only. This design cannot isolate the retry assertion's effect.

Both packaged controls passed independent grading ([inventory](reference.json), [overview](focus-reference.json)). CLI and MCP parity checks covered the examples, database inventory, explicit selectors and live queries ([inventory](parity.json), [overview](focus-parity.json)). The reference test replay passed at 13,733 scan entries.

Keep all attempts. Report independent grades, submitted suite replays, inspection frequency, token breakdown, time and net nonblank production and test lines. Usage updates can overshoot the budget.

## Reproduction

Use the private [#396 environment](../publication-budget-396/README.md#reproduction). Publish the SDK, CLI and MCP from 46d29bd2 with version 0.1.0-eval.46d29bd2. Stage the #361 workspace with the [stage helper](../publication-observation-1060/stage.py) and [manifest](dependency-manifest.json). Export the locked package snapshot, copy the #396 application reference sources and tests to a separate control, apply control.patch, update the test package versions and relock. Restore the original inspection export beside both tools. Copy trees, stages, tools, packages.json, control and inspection.json to ROOT/focus. Add only the OVERVIEW object defined in paired.py as the top-level overview in both focused exports. Update the focused inspection.json export SHA-256.

Run from this directory with the benchmark Python paths configured. Keep all generated private inputs and transcripts outside the repository.

```sh
python3.13 ../publication-runtime-386/preflight.py "$ROOT" "$PREVIOUS" --outbox
python3.13 ../publication-runtime-386/preflight.py "$ROOT/focus" "$PREVIOUS" --outbox
python3.13 ../publication-context-375/participant_tests.py "$ROOT" control
python3.13 paired.py "$ROOT" "$BINARY" prepare
python3.13 paired.py "$ROOT" "$BINARY" batch
python3.13 evidence399.py "$ROOT" replay 0 1 2 3 4 5 6 7 8 9
python3.13 evidence399.py "$ROOT" report .
```
