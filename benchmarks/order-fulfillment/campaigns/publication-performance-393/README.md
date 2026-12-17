# Warehouse telemetry with publication routing and PostgreSQL performance inspection

[Evaluation #393](https://github.com/cohesivesystems/cohesive-evals/issues/393) · [Routing #1095](https://github.com/cohesivesystems/cohesive/issues/1095) · [Performance #1097](https://github.com/cohesivesystems/cohesive/issues/1097) · [Historical control #386](../publication-runtime-386/README.md)

## Design

Five new GPT-6.2 Sol sessions use the same published order, 60,000 uncached-input-plus-output budget and task as #386. They receive the same original application and package feed at 16564687, package snapshot, warehouse database and search restore. Only the discovery tools and the runner wiring for the treatment change. The author receives no new instructions. [Pins](pins.json) distinguish the application sdk from toolSource. The runner rejects drift in other fields against the prior pins.

The tools add current page routing by capture key and a bounded PostgreSQL performance command. The latter reports cumulative table and index read counters and up to 16 indexes. An optional text column adds a generic equality plan without executing the lookup. This plan has no application parameters, joins, ordering or custom collations. PostgreSQL statistics can lag and include other sessions. The official independent read budget uses the existing evaluator.

[Preflight evidence](parity.json) covers the restored warehouse in a separate namespace. CLI and MCP agreed on direct stock key A and order H0000 through the assignment table to page H. The stock location plan returned a sequential scan estimate with the same counters before and after planning. The [reference implementation](reference.json) passed with 13,509 scan entries against 48,000.

## Reproduction

Use Python 3.13, the private artifacts described in [#386](../publication-runtime-386/README.md#reproduction), and the same pinned controller. ROOT is a fresh directory containing independent copies of PREVIOUS/trees, stages, inspection.json and packages.json from #386. ORIGINAL contains the #361 starter. Build both tools from ca46a6c4 with the SDK diffs 53f164e7..0ab53e9c and 0ab53e9c..793efe76 applied in sequence. This preserves the original exclusion of the unrelated transactional helper. Publish each with dotnet publish in Release, Version=0.1.0-eval.793efe76 into ROOT/tools under its project name and install the unchanged reviewed cohesive.database.json in both directories.

```sh
python3.13 ../publication-runtime-386/preflight.py "$ROOT" "$PREVIOUS" --performance
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" prepare "$ORIGINAL" 393
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" batch 393
```

Copy the audited results.csv into this directory before generating the activity tables. The first two positional archives are unused in this mode. Both classifiers require the five published submission hashes and matching charged and gross totals. CLI counts are shell batches mentioning a command. MCP counts distinguish completed and unsuccessful calls. The plan and route columns count requests with the optional column and source arguments.

```sh
python3.13 ../publication-inspection-384/compare_activity.py "$CONTEXT" "$INSPECTION" "$OUT" "$PREVIOUS" "$ROOT"
```
