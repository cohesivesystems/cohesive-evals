# Live publication inspection during warehouse authoring

[Evaluation #386](https://github.com/cohesivesystems/cohesive-evals/issues/386) · [Lookup and runtime #1086](https://github.com/cohesivesystems/cohesive/issues/1086) · [Assertions #1087](https://github.com/cohesivesystems/cohesive/issues/1087) · [Baseline #384](../publication-inspection-384/README.md)

## Results

Five fresh GPT-6.2 Sol trials passed independent grading and all five submitted test projects passed unchanged on a clean replay. Each graded application delivered five records under two injected transient failures. The historical control had two unchanged test passes, two incorrect HTTP status expectations and one temporary SQL probe left in a test. This is a small sequential comparison of a bundle. It cannot isolate the effect of any one feature.

| Measure | #384 | #386 |
|---|---:|---:|
| Independent passes | 5/5 | 5/5 |
| Unchanged participant test passes | 2/5 | 5/5 |
| Short relation MCP requests completed | 0/12 | 25/25 |
| Mean charged tokens | 60,752 | 60,570 |
| Mean gross tokens including cached input | 1,265,418 | 1,295,380 |
| Median author seconds | 291 | 283 |
| Median production / test LOC | 161 / 274 | 180 / 265 |
| Median PostgreSQL scan entries | 13,672 | 13,690 |

All five submissions used ReplacementCount, AssertReplacement, AssertRetries and AssertDelivered. All five inspected publication state, three through MCP and three through CLI with one using both. [Tool counts](adoption.csv) count CLI shell batches mentioning a command. Fixture mentions there refer to database fixture requests, separate from C# test APIs. [Graded results](results.csv) and test replay are distinct. Trial 1, 4, 3, 2 and 5 replay scan entries were 13,072, 13,732, 14,169, 13,392 and 13,476 respectively.

### Mean charged tokens by activity

| Activity | #384 | #386 |
|---|---:|---:|
| Opening | 2,308 | 2,308 |
| SDK discovery | 6,263 | 5,623 |
| Source inspection | 6,488 | 7,554 |
| Schema and fixture tools | 2,341 | 1,496 |
| Publication tool | 0 | 167 |
| Database probes | 7,157 | 4,114 |
| Editing | 8,155 | 8,589 |
| Verification | 485 | 917 |
| Mixed | 19,373 | 22,595 |
| Unassigned | 8,183 | 7,207 |

[Revised classification](revised.csv) uses the same probe-name rules as #384. [Original classification](original.csv) retains the narrower rules. Rows round independently. Both classifications assign token updates to nearby activities, with mixed batches kept separate. Probe counts miss custom paths such as trial 4's warehouse-queries. All five authors still built database probes. The lower attributed database cost is uncertain given those omissions and increased mixed activity. Mean uncached input increased from 49,266 to 49,779 and mean output fell from 11,486 to 10,791. All sessions reached the 60,000 charged-token threshold at a usage update. There is no evidence of an overall token saving at this cap.

## Treatment and controls

The treatment bundles three changes. The static schema export accepts unique short names, the Elastic fixture provides semantic assertions and the CLI and MCP can read a live PostgreSQL publication. The author packet contains no hint about the new features. The benchmark preserves the original application starter, controller model and version, task, budget, stores, execution server and grading harness. The package set, CLI, MCP and generated package snapshot change together. The controller binds the evaluator-owned MCP sidecar to the individual offline participant's loopback. Each session has its own restored database, separate from the grading restore.

[Qualification](parity.json) verified the static inventory, table, view, fixture and compiled discovery examples. A short lookup for picking_line resolved to public.picking_line. The CLI and MCP agreed on publication warehouse/picks, target warehouse-pick-pages-milli, active generation g1, both direct sources and both indirect dependencies. Without running the worker, one stock update and one line update took pendingInputs and pendingChanges from zero to one each. The [unchanged reference](reference.json) passed with 13,517 scan entries against a 48,000 budget.

```sh
cohesive database --relation picking_line
cohesive publication --id warehouse/picks
```

The publication tool reads a committed snapshot on each call. It reports queue counts and registered dependencies, without showing edit payloads. It cannot attest that the worker or search cluster is healthy. The fixture methods operate on recorded attempts. Wait for eventual delivery before making assertions.

```csharp
fixture.AssertReplacement("W8");
fixture.AssertRetries("W8", expected: 2);
fixture.AssertDelivered(expected: 1);
```

## Reproduction

Use the [#384 setup](../publication-inspection-384/README.md#reproduction) with Python 3.13 and the same private archives. Build from ca46a6c4 plus the 53f164e7..0ab53e9c and 0ab53e9c..16564687 SDK diffs, excluding the unrelated transaction helper in both arms. The [manifest](dependency-manifest.json) records the base, deltas and package hashes. Place the matching 0.1.0-eval.16564687 feed and published tools under ROOT. Use the original #361 starter and the [stage helper](../publication-observation-1060/stage.py). Export packages.json with the matching CLI assemblies. Copy the #384 inspection.json and identical reviewed cohesive.database.json files into their original positions. PREVIOUS is the private #384 workspace.

```sh
python3.13 preflight.py "$ROOT" "$PREVIOUS"
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" prepare "$ORIGINAL" 386
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" batch 386
```

Use the published results.csv for the activity audit. CONTEXT is the historical #375 archive. The runtime comparison uses PREVIOUS and ROOT.

```sh
python3.13 ../publication-inspection-384/compare_activity.py "$CONTEXT" "$PREVIOUS" "$OUT" "$ROOT"
```

For an unchanged participant test replay, run from this directory with the project environment above. Only trial 2 expects the application DLL argument.

```sh
for trial in 1 4 3 2 5; do
  PYTHONPATH="../publication-context-375:$PYTHONPATH" python3.13 - "$ROOT" "$trial" <<'PY'
from pathlib import Path
import sys
from participant_tests import replay

result = replay(Path(sys.argv[1]), sys.argv[2], pass_dll=sys.argv[2] == "2")
print(result.stdout, result.stderr)
sys.exit(result.returncode)
PY
done
```
