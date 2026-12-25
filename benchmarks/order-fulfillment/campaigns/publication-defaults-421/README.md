# Publication discovery defaults · #421

[Issue](https://github.com/cohesivesystems/cohesive-evals/issues/421) · [SDK change](https://github.com/cohesivesystems/cohesive/issues/1128) · [Pins](pins.json) · [Randomized order](order.json)

## Protocol

Compare five fresh paired GPT-6.2 Sol sessions per deployment. Each pair runs together with separate controllers and restored stores. Both sessions have 45 minutes and 40,000 uncached input plus output tokens. The controller checks usage after model updates, so an update can cross the threshold. Each session begins with the same [#417](../publication-sdk-417) application, 2c9eb077 package bytes, template, catalog input, synthetic overview, database, search snapshot and task. Both packets replace the opaque version sentence with [the HTTP encoding contract](headers.txt). Historical packets remain frozen.

Only the published discovery tools differ. Previous uses 2c9eb077. Improved uses c3d728e6 with compact default signatures, detailed opt-in, publication template guidance and a read-only PostgreSQL cloning check. The template was installed on both arms. These trials measure the combined change. They cannot isolate any individual feature or estimate the effect of the shared header clarification.

The unchanged reference passed both warehouse grades with 13,506 and 13,530 scan entries respectively against a 48,000 allowance. Both transports agreed on fixture, live and performance queries. The new check found database creation and source template permission, no competing sessions or prepared transactions and a writable default. This was a point-in-time inspection.

## Results

[Trial data](results.csv) · [Activity data](activities.csv) · [Probe review](probe-review.json)

All ten independent grades passed with five accepted records and two injected search failures each. All ten unmodified submitted suites passed on fresh restores. Values below are medians across all five trials per arm. LOC is the net change in nonblank application or test lines, excluding SDK work.

| Discovery | Independent | Test replays | Charged | Gross | Production LOC | Test LOC | Scans | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Previous | 5/5 | 5/5 | 40,721 | 775,455 | 44 | 130 | 13,704 | 151.6 |
| Improved | 5/5 | 5/5 | 40,380 | 668,076 | 36 | 147 | 13,564 | 148.3 |

The clearest change was test setup. All five previous authors hit NU1101 for Microsoft.Extensions dependencies while building hand-written test projects. Slots 1, 3 and 4 repaired the framework reference. Slots 6 and 8 switched to the Web SDK. All five improved authors received the template command in discovery output and successfully generated the project. None hit that restore error. Slot 7 retried without the unsupported --no-restore option. No replay failed on header encoding.

All five improved authors used cloning inspection. The only custom permission probe was previous slot 4, which temporarily queried the role in a test program. Single-symbol requests fell from 56 to 36 and multi-symbol requests rose from 4 to 18. One detailed request was made. Four authors per arm used typed delivery assertions and all ten used retry assertions. All discovery calls observed here used CLI. MCP parity was checked separately.

Production LOC fell in four pairs. Gross usage fell in three pairs. Every author reached the token threshold. Five pairs with this stopping rule cannot establish a cost reduction or a correctness advantage. For the next comparison, record time and token usage at the first passing participant suite in addition to final grades. This would distinguish earlier success from additional verification under a fixed cap.

### Mean charged tokens per session

| Activity | Previous | Improved |
|---|---:|---:|
| SDK discovery | 4,403 | 4,651 |
| Database inspection | 6,424 | 4,893 |
| Publication inspection | 1,804 | 864 |
| Performance inspection | 0 | 1,289 |
| Source inspection | 8,946 | 9,174 |
| Editing | 4,459 | 2,390 |
| Verification | 1,089 | 2,663 |
| Mixed | 6,364 | 5,859 |
| Opening | 1,072 | 2,455 |
| Other | 500 | 1,268 |
| Unassigned | 5,744 | 4,964 |

The #410 heuristic assigns input to the preceding activity and output to the current action. Multi-command batches can obscure the cost of individual tools. A zero attributed cost can include calls inside mixed batches. The separate overlapping SDK batch estimate rose from 14,456 to 15,442. Activity rows reconcile to the controller totals before rounding. Feature counts come from archived command and output matches, with separate manual review of custom probes and transient errors.

## Reproduction

Start from the private #417 archive in PRIOR. For both arms copy only improved/{trees,stages,control,inspection.json,packages.json} into ROOT/previous and ROOT/improved. Copy the original improved/tools into ROOT/previous/tools. Build the two treatment tools from a clean archive of the pinned SDK discovery revision with dotnet publish in Release and Version=0.1.0-eval.c3d728e6. Put each output under ROOT/improved/tools with the original directory name and identical cohesive.database.json. Copy eng/templates and the CLI README into its CLI directory. Save the full SDK commit in ROOT/revision. Use the Python paths, Docker images and exec server from #417.

```sh
python3.13 ../publication-runtime-386/preflight.py "$ROOT/previous" "$PRIOR/improved" --compact
python3.13 ../publication-runtime-386/preflight.py "$ROOT/improved" "$PRIOR/improved" --cloning
python3.13 defaults.py "$ROOT" "$BINARY" prepare "$PRIOR"
python3.13 defaults.py "$ROOT" "$BINARY" batch
```

Verify the test launch commands and review each frozen action stream for custom database utilities before replay. Record classifications as none, probe or probe-only in probe-review.json. Exclude standalone role queries from behavioral tests. Keep official grades unchanged. Publish only aggregate evidence.

For this archive, slot 8 requires the integration flag. The second command adds #421 adoption and transient failure measurements to the standard report.

```sh
python3.13 defaults.py "$ROOT" "$BINARY" replay 0 1 2 3 4 5 6 7 8:integration 9
python3.13 features.py "$ROOT"
```
