# Warehouse telemetry with validated trace context and publication test helpers

[Evaluation #395](https://github.com/cohesivesystems/cohesive-evals/issues/395) · [SDK #1104](https://github.com/cohesivesystems/cohesive/issues/1104) · [Historical control #393](../publication-performance-393/README.md)

## Findings

All five fresh applications passed independent grading and all five submitted test programs passed unchanged. Every application used PublicationTag.FromHeaders, PublicationContext.ExecuteTaggedAsync and IsSampled. Every test used WaitUntilReadyAsync, WaitForDeliveryAsync and PublicationScanMeter. Four authors used CLI without any recorded MCP calls, and one used MCP. Each author obtained at least one generic performance plan.

| Measure | #393 | #395 |
|---|---:|---:|
| Independent passes | 4/5 | 5/5 |
| Unchanged test passes | 2/5 | 5/5 |
| Median production LOC added | 170 | 117 |
| Median test LOC added | 265 | 212 |
| Median author seconds | 270 | 257 |
| Mean charged tokens | 61,495 | 60,685 |
| Mean uncached input | 50,772 | 51,270 |
| Mean output | 10,723 | 9,415 |
| Mean cached input | 1,071,493 | 1,340,482 |
| Mean gross tokens | 1,132,988 | 1,401,167 |
| Median PostgreSQL scan entries among passes | 13,692.5 | 13,546 |

[Trial results](results.csv) include the failed historical submission in LOC and usage comparisons. Each #395 application delivered five accepted records with two forced search failures. The samples are small and sequential. Earlier #386 also achieved 5/5 on both correctness checks. The reduction in production LOC is consistent across these five trials, with a range of 113–132 compared with 149–183 in #393.

### Unchanged participant replays

Each test ran separately on a restored database using the [participant replay helper](../publication-context-375/participant_tests.py) with pass_dll=False for all five. The test scenarios and measurement boundaries vary by submission. Only the independent evaluator determines the official read count.

| Trial | Official reads | Test-reported reads | Production / test LOC | Additional `pg_stat_user_*` queries in test source |
|---|---:|---:|---:|---|
| 1 | 13,534 | 12,906 | 117 / 170 | No |
| 4 | 13,558 | 17,585 | 117 / 216 | No |
| 3 | 13,546 | 14,730 | 113 / 160 | Yes |
| 2 | 13,539 | 12,896 | 131 / 213 | Yes |
| 5 | 13,680 | 12,926 | 132 / 212 | Yes |

The [tool counts](adoption.csv) show zero shell batches matching the historical standalone probe rule, down from 18. The rule misses custom utilities and inline code. Three of five test programs retained SQL to report per-table activity, down from five. These queries sometimes use idx_tup_fetch, which omits entries served without heap fetches. Their budget assertions use the SDK meter. A per-relation delta API using the meter's existing snapshots could remove this remaining SQL.

### Mean charged tokens by activity

| Activity | #393 | #395 |
|---|---:|---:|
| Opening | 2,308 | 3,972 |
| SDK discovery | 4,319 | 6,459 |
| Source inspection | 8,526 | 11,772 |
| Schema and fixture inspection | 1,002 | 5,244 |
| Publication inspection | 0 | 1,796 |
| Performance inspection | 214 | 1,318 |
| Database probes | 6,096 | 0 |
| Editing | 7,839 | 4,428 |
| Verification | 728 | 2,424 |
| Mixed | 22,063 | 10,693 |
| Unassigned | 8,401 | 11,101 |
| Other | 0 | 1,478 |

[Revised classification](revised.csv) and [original classification](original.csv) both reconcile to the recorded totals. Individual rows round independently. Categories approximate usage near tool calls. Mixed actions are reported separately. The number of usage updates increased from 26.8 to 34.8 per trial. Opening input was 12,420 tokens in each session, with cached shares ranging from zero to 12,288 in #395. The 60,000 charged-token threshold was reached in every trial. Lower output and editing effort did not translate into a clear total-token saving.

## Design

Five fresh GPT-6.2 Sol sessions in the [same fixed order](order.json) use the original #361 application starter. The [runner](../publication-observation-1060/repeat.py) verifies controller, budget, task, author packet, inherited database and search archives, discovery tool inventory and evaluator hashes. It normalizes the package revision in project references and verifies the remaining starter source against the original. Both arms include live performance and capture inspection.

[Application packages](dependency-manifest.json) use 49689cb4. The old #393 feed omitted the transactional helper from 53f164e7. This feed restores it alongside traceparent validation, sampling decisions, readiness and delivery polling, and a PostgreSQL scan meter. CLI and MCP use the same version with a guide link fix from 59e00579. [Pins](pins.json) record both revisions. This sequential comparison measures the bundle. Individual feature effects cannot be separated.

## Reference qualification

The [control patch](control.patch) is excluded from all author sessions. It replaces transaction management with PublicationTag.FromHeaders and ExecuteTaggedAsync. The exporter uses IsSampled to omit trace fields while preserving unsampled metrics. The test uses WaitUntilReadyAsync, WaitForDeliveryAsync and PublicationScanMeter. Its scan meter observes all user tables on an isolated database. The independent evaluator continues to compute its own scan deltas.

| Reference file | Before | After |
|---|---:|---:|
| Quantities.cs | 58 | 52 |
| CorrectionTelemetry.cs | 126 | 126 |
| Test Program.cs | 248 | 230 |
| Test project file | 6 | 7 |

Counts include comments and blank lines. The [independent grade](reference.json) passed with 13,508 scan entries. A separate reference test run passed with 13,730. The [CLI and MCP checks](parity.json) cover three compiled examples, direct and indirect routing and a bounded performance lookup.

## Reproduction

Use Python 3.13 and the same private artifacts and environment as [#393](../publication-performance-393/README.md#reproduction). ROOT is a fresh directory. ORIGINAL is the #361 workspace and PREVIOUS is the #393 workspace. Place the matching feed and manifest in ROOT/feed. Publish CLI and MCP from 59e00579 with Version=0.1.0-eval.49689cb4, retaining both copies of the reviewed database export and inspection.json. Run the stage helper with the manifest SHA-256. Export packages.json from the staged application with the package snapshot helper and the new CLI assemblies, moving the output to ROOT.

For ROOT/control copy the staged work, then overlay the previous control's application C# files and tests. Apply control.patch there and use sdk_release.relock on tests/Warehouse.Publication.Tests. Keep all of these changes out of the staged author tree.

```sh
python3.13 ../publication-runtime-386/preflight.py "$ROOT" "$PREVIOUS" --trace
python3.13 ../publication-context-375/participant_tests.py "$ROOT" control
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" prepare "$ORIGINAL" 395
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" batch 395
```

After copying the audited results.csv here, supply the historical archive paths followed by PREVIOUS and ROOT. The activity audit checks each patch hash and reconciles charged and gross totals before writing the tables.

```sh
python3.13 ../publication-inspection-384/compare_activity.py "$CONTEXT" "$INSPECTION" "$OUT" "$RUNTIME" "$PREVIOUS" "$ROOT"
```
