# Warehouse telemetry with validated trace context and publication test helpers

[Evaluation #395](https://github.com/cohesivesystems/cohesive-evals/issues/395) · [SDK #1104](https://github.com/cohesivesystems/cohesive/issues/1104) · [Historical control #393](../publication-performance-393/README.md)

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
