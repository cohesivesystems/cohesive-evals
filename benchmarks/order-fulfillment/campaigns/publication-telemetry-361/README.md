# Tracing warehouse publication · #361

[Protocol](../../tasks/publication-telemetry/README.md) · [Author task](../../tasks/publication-telemetry/task.md) · [Input hashes](pins.json) · [Randomized blocks](order.json) · [Live controls](controls.json)

Five fresh sessions per configuration start from the three qualified online quantity references. The task is adding telemetry to an existing migrated application. No author has to implement the preceding migration. The trial unit is one independent author turn followed by offline grading on another clean restore. Five shuffled blocks each contain raw SQL Alchemy, native Alchemy and Cohesive with package-only MCP and CLI. Schedule seed 361 fixes the order within each block. Blocks may overlap on separate controllers. Slot numbers are identifiers, not wall-clock ranks.

The controller, effort default, time limit of 45 minutes, and budget of 60,000 uncached input plus output tokens match [#351](../warehouse-capture-351/README.md). Gross includes cached input. Keep budget stops in the denominator. Count net nonblank production and test source lines with the same helper as the earlier comparison. Exclude generated build artifacts and SDK implementation costs. These are change-scope diagnostics.

Before dispatch the unchanged migration references all passed on fresh stores. Restoring the dumps without planner statistics caused 473,815 reads for raw Alchemy and 451,552 for Cohesive during early calibration. Restore the #359 vacuum and analyze step on every grade. Final live wire controls passed at 8,961 raw, 9,463 native and 13,714 Cohesive reads. The control exporter is scripted. Its successes are excluded from all participant scores.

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
