# Tracing warehouse publication · #361

[Protocol](../../tasks/publication-telemetry/README.md) · [Author task](../../tasks/publication-telemetry/task.md) · [Input hashes](pins.json) · [Randomized blocks](order.json) · [Live controls](controls.json)

Five fresh sessions per configuration start from the three qualified online quantity references. The task is adding telemetry to an existing migrated application. No author has to implement the preceding migration. The trial unit is one independent author turn followed by offline grading on another clean restore. Five shuffled blocks each contain raw SQL Alchemy, native Alchemy and Cohesive with package-only MCP and CLI. Schedule seed 361 fixes the order within each block. Blocks may overlap on separate controllers. Slot numbers are identifiers, not wall-clock ranks.

The controller, effort default, time limit of 45 minutes, and budget of 60,000 uncached input plus output tokens match [#351](../warehouse-capture-351/README.md). Gross includes cached input. Keep budget stops in the denominator. Count net nonblank production and test source lines with the same helper as the earlier comparison. Exclude generated build artifacts and SDK implementation costs. These are change-scope diagnostics.

Before dispatch the unchanged migration references all passed on fresh stores. Restoring the dumps without planner statistics caused 473,815 reads for raw Alchemy and 451,552 for Cohesive during early calibration. Restore the #359 vacuum and analyze step on every grade. Final live wire controls passed at 8,961 raw, 9,463 native and 13,714 Cohesive reads. The control exporter is scripted. Its successes are excluded from all participant scores.

## Results

All 15 fresh submissions were frozen and graded. [Per-trial evidence](results.csv) includes the submission hash, budget stop, test and production line deltas, and search failures observed by the gateway. Medians include failed and truncated submissions except for reads, which use passing submissions only.

| Configuration | Passed | Token stops | Charged | Gross | Production LOC Δ | Test LOC Δ | Passing reads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Raw SQL Alchemy | 5/5 | 0 | 52,123 | 638,596 | +152 | +258 | 6,612 |
| Native Alchemy | 5/5 | 0 | 53,369 | 717,671 | +141 | +240 | 9,117 |
| Cohesive with MCP | 2/5 | 5 | 62,257 | 830,268 | +228 | 0 | 19,069.5 |

The controller stops on usage notifications. A turn can cross 60,000 before the next notification. All five Cohesive sessions crossed the cap. Treat these as censored observations of the effort needed to finish. Passing requires a working implementation on independent checks. Participant test counts are diagnostic. The inherited LOC helper counts nonblank source outside build directories, including scratch code. In particular, Cohesive trial 4 added 66 lines of inspection utilities and no application change. The two passing Cohesive implementations added 320 and 315 production lines, respectively. Neither added tests.

### Where the work went

* All ten Alchemy submissions edited the same inherited TypeScript publication module. Its worker already holds a dirty location, invokes the page query and awaits a single HTTP write. Authors can instrument the actual write there. The two arms differ in order persistence and share this publisher, so five passes each tell us little about differences in those persistence models.
* Both successful Cohesive submissions (2 and 3) wrapped the index target. Both read the correction context and re-read the page in one PostgreSQL transaction when context existed. Their comments identify the same race where a newer correction could arrive after the original page read. Both counted transient failures in a local retry loop before reporting success. That extra work is a candidate for [SDK #1060](https://github.com/cohesivesystems/cohesive/issues/1060). This task does not directly inject a same-site race.
* Cohesive trials 1 and 4 built but lacked the required migration exit path. Both timed out on the first migration. Trial 5 implemented migration and some telemetry, but left the original search destination in place. The two initial page changes arrived, while the evaluator observed no gateway writes and zero of two required exports. Subsequent obligations in those trials remain unobserved.
* Passing Cohesive authors made one and zero MCP tool calls. The other three made 16, 8 and 9. CLI access was available throughout. These are descriptive counts. Authors choose when to seek help, and this comparison did not randomize discovery use.

The raw SQL reference handled this change well. The result applies to the supplied publishers and this pinned SDK. It cannot isolate a language, SDK or raw SQL effect. Next, compare the same Cohesive starter with and without an SDK hook that supplies the source context and completed retry count for the page already read. Keep the workload, cap and grading fixed.

### Evidence checks

Raw SQL trial 2 completed its author turn before the author-side Elasticsearch process stopped during final snapshot collection. The original dispatch, events, usage, source and patch were retained using the source-only freeze path. The disposable final author stores were unavailable. Grading used the same independent clean restores as every other submission. No author turn was replaced or excluded.

Run `python3.13 audit.py "$ROOT" results.csv` from this campaign directory with retained private runs. The audit verifies the 15 unique slots, saved source manifests, patch hashes, token arithmetic, LOC, independent grade records and five deliveries with two injected search failures per pass.

The [#1060 repeat](../publication-observation-1060/README.md) compares the same five Cohesive slots after adding publication observation.

## Reproduction

Use a private writable ROOT, the OUT trees from [#359](../../tasks/incremental-publication/README.md), the verified CAPTURE workspace from #351, and its pinned BINARY. Run in the publication-telemetry task directory. New logical dumps and search snapshots have independent digests. Reuse the exact archived inputs for a byte-identical replay. Keep private artifacts outside author workspaces.

```sh
cp -R "$CAPTURE/tools" "$ROOT/"
cp "$CAPTURE/packages.json" "$ROOT/"
for arm in alchemy cohesive-mcp alchemy-native; do
  python3.13 checkpoint.py "$ROOT" "$OUT" "$CAPTURE" "$arm"
  python3.13 telemetry.py "$ROOT" "$arm"
done
python3.13 campaign.py "$ROOT" "$BINARY" prepare
python3.13 campaign.py "$ROOT" "$BINARY" batch
```

The runner verifies input hashes at every dispatch. It preserves the author transcript, patch, application, stores and grade privately. Completed slots are skipped. Investigate an interrupted author session before resuming. Reuse its saved submission for a grader retry.
