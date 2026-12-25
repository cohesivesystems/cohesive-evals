# Warehouse telemetry with publication routing and PostgreSQL performance inspection

[Evaluation #393](https://github.com/cohesivesystems/cohesive-evals/issues/393) · [Routing #1095](https://github.com/cohesivesystems/cohesive/issues/1095) · [Performance #1097](https://github.com/cohesivesystems/cohesive/issues/1097) · [Historical control #386](../publication-runtime-386/README.md)

## Results

The new tools did not reduce charged tokens. Three of five authors obtained live counters. Only one successfully requested the generic plan and one explained a capture key. Independent grading fell by one pass. Five trials against a historical comparison cannot establish whether either tool caused the difference.

| Measure | #386 | #393 |
|---|---:|---:|
| Independent pass | 5/5 | 4/5 |
| Unchanged participant test pass | 5/5 | 2/5 |
| Mean charged tokens | 60,570 | 61,495 |
| Mean gross tokens | 1,295,380 | 1,132,988 |
| Mean cached input | 1,234,810 | 1,071,493 |
| Mean uncached input | 49,779 | 50,772 |
| Mean output | 10,791 | 10,723 |
| Median author seconds | 283 | 270 |
| Median production / test LOC added | 180 / 265 | 170 / 265 |
| Median PostgreSQL entries on passes | 13,690 | 13,692.5 |

Every trial reached the 60,000 charged-token threshold, which is checked on usage updates. Cached input accounts for the reduction in gross tokens. [Per-trial results](results.csv) include failures in usage and LOC. Four passing applications each delivered five records through two injected search failures. Trial 2 stopped during the first wave, before the evaluator measured reads.

### Replay and diagnosis

| Trial in dispatch order | Independent | Unchanged tests | Separate diagnostic copy |
|---|---|---|---|
| 1 | Pass | Startup timed out twice | Changed the retained-publication startup wait from 5 to 30 seconds. Tests passed. |
| 4 | Pass | Missing /tmp/warehouse-select.sql | Removed the temporary file read and its diagnostic EXPLAIN loop. Tests passed. |
| 3 | Pass | Pass | None |
| 2 | 0/2 accepted in first wave | Timed out awaiting telemetry | Fixed regex anchors and connection ownership. Independent replay passed with 13,664 entries and the original tests passed. |
| 5 | Pass | Pass | None |

In trial 2 the generated regex began with literal A and ended with literal z. Both corrections reached search but the application discarded their context. Restoring the missing backslashes in the C# verbatim string exposed an HTTP 500 when the code reassigned the connection of a data-source-created command. Opening the connection first and constructing the command on it fixed the second failure. The SDK helper ExecuteTaggedAsync is excluded from both application pins. Testing it with a shared traceparent parser would target this failure directly.

These diagnostic copies are excluded from the scores. Reproduce unchanged tests using [the #386 replay procedure](../publication-runtime-386/README.md#reproduction), passing the application DLL only to trials 3 and 4.

### Tool adoption and effort

[Adoption](adoption.csv) counts five CLI batches mentioning performance, including a help call and a rejected positional argument. Trial 1 inspected picking_line and obtained a generic stock location plan, then explained the W8-255 order key to page W8. Trial 3 read four tables in a shell loop. Trial 4 recovered from the CLI argument error with four completed MCP counter calls. It kept a separate EXPLAIN ANALYZE for its actual page query. Trials 2 and 5 wrote standalone database probes without calling performance. No trial used the MCP route selector.

| Activity, mean charged tokens | #386 | #393 |
|---|---:|---:|
| Opening | 2,308 | 2,308 |
| SDK discovery | 5,623 | 4,319 |
| Source inspection | 7,554 | 8,526 |
| Schema and fixture inspection | 1,496 | 1,002 |
| Publication inspection | 167 | 0 |
| Performance inspection | 0 | 214 |
| Database probes | 4,114 | 6,096 |
| Editing | 8,589 | 7,839 |
| Verification | 917 | 728 |
| Mixed | 22,595 | 22,063 |
| Unassigned | 7,207 | 8,401 |

[Revised rules](revised.csv) match the #386 probe names. [Original rules](original.csv) identify fewer utilities. Both reconcile to recorded totals. Rows round independently. Tool calls sharing an update with other categories land in mixed, including all #393 publication calls. A zero there means no separately attributed tokens. Recognized probe batches fell from 24 to 18, but names such as warehouse-queries, warehouse-page and warehouse-plan-log escape the rule. Neither counter alone measures all SQL investigation.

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
