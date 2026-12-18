# Publication SDK comparison

[Experiment #417](https://github.com/cohesivesystems/cohesive-evals/issues/417) follows the [archived replay](../publication-lookup-414) with five [fresh pairs](order.json). Each pair runs concurrently. GPT-6.2 Sol receives the unchanged standard #410 request with 45 minutes or 40,000 uncached input plus output tokens. All ten dispatches must match the same prompt digest. Usage can overshoot on the last update.

The [pins](pins.json) retain the task, application and synthetic warehouse, inspection export with overview, controller and policy. The previous arm uses #410 binaries at 46d29bd2. The improved arm uses 2c9eb077 including compact lookup in CLI and MCP, typed fixture assertions, and the source template installed in the disposable dotnet CLI home before authoring. The read-only CLI directory also contains the improved CLI README and template source. No feature-specific instructions are added. Generated lockfiles and package snapshots differ. This measures a bundle and spontaneous adoption.

Both controls passed independent grading ([previous](previous-reference.json), [improved](improved-reference.json)). Preflight verified CLI and MCP parity on each release ([previous](previous-parity.json), [improved](improved-parity.json)). The template smoke test ran with the participant container limits and offline feed.

Report all attempts. Measure independent grades and separate test replays, net nonblank production and test LOC, token usage and SDK activity, custom inspection utilities and use of the new APIs. Preserve existing #410 activity rules, separating compact from single-symbol commands. The replay of an inspection-only executable does not count as a test pass.

## Results

[Trials](results.csv) · [Activity](activities.csv) · [Probe review](probe-review.json)

All ten applications passed independent grading, including five delivered records and two injected search failures each. All authors received the fixture overview and reached the budget threshold. Counts include every trial. Numerical measurements below are medians across five sessions.

| SDK | Independent | Submitted tests | Charged | Gross | Production LOC | Test LOC | Scan entries | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Previous | 5/5 | 1/5 | 40,581 | 650,714 | 51 | 219 | 13,691 | 153.0 |
| Improved | 5/5 | 2/5 | 40,853 | 697,733 | 39 | 215 | 13,688 | 147.1 |

Improved submissions added fewer production lines in three pairs and more in two. The 24% median difference excludes SDK implementation costs. Test LOC includes a six-line permissions probe. Usage stops on controller updates and can exceed 40K. Neither the capped totals nor five pairs establish lower token cost or a reliable pass-rate improvement.

### Adoption

Improved slots 0, 4 and 9 used compact lookup and included typed AssertDelivery calls. Slot 4 made three MCP batch calls. The other two made two CLI batches apiece. Slot 9 never reached its assertions due to offline restore. No author invoked the preinstalled template. The previous arm issued 83 single-symbol lookups. The improved arm issued 58 single and seven compact requests. The [archived comparison](../publication-lookup-414) assumed all symbols could use the compact path. Real adoption was partial.

Three authors per arm wrote exploratory database utilities. Much of this work concerned permissions to create a database clone, outside the scope of the exported schema.

### Token usage by activity

Mean charged tokens per trial using the #410 heuristic. Input goes to the preceding activity and output to the current one. Mixed commands can shift attribution.

| Activity | Previous | Improved |
|---|---:|---:|
| SDK discovery | 5,687 | 5,917 |
| Database inspection | 5,758 | 2,890 |
| Publication inspection | 1,768 | 2,204 |
| Source inspection | 9,040 | 10,040 |
| Editing | 2,273 | 5,306 |
| Verification | 5,540 | 4,621 |
| Mixed | 6,912 | 6,480 |

The overlapping whole-batch SDK estimate averaged 15,359 vs 15,942. Fewer lookup requests did not translate to a demonstrated total token saving.

### Test diagnostics

* Slots 0, 3 and 4 passed. Slot 1 omitted tests. Slot 2 left only a role probe, classified missing with its restore failure preserved in the replay column.
* Slots 5, 6 and 7 sent a Greek alpha in an HTTP header. Each passed on an isolated copy with only that character replaced by ASCII a.
* Slots 8 and 9 omitted the ASP.NET Core framework reference in their console test projects. Adding just that reference restored both offline and slot 9 passed. Slot 8 then hit the same header error and passed after the additional ASCII correction.

All five failed behavioral suites passed these diagnostic replays. No original grade was replaced. Prioritize making the existing template visible through fixture lookup and explaining HTTP header encoding at the task boundary.

## Reproduction

Use the [#410](../publication-entry-410) private standard archive in ROOT/previous, copying only the qualified starter, stages, inspection export, control, tools and package snapshot. Save the original dispatch packet verbatim as ROOT/standard-prompt.txt. Use ROOT/improved with the same inputs refreshed through sdk_release.upgrade and the [feed manifest](dependency-manifest.json) in ROOT/feed. Relock the control tests, update the stage source manifest and export the refreshed package snapshot. Publish both improved tools at the pinned SDK version and copy the same reviewed overview export to both. Include the SDK CLI README and eng/templates under tools/Cohesive.Sdk.Cli. Use the same Python paths and server as #410.

```sh
python3.13 ../publication-runtime-386/preflight.py "$ROOT/previous" "$PRIOR" --outbox
python3.13 ../publication-runtime-386/preflight.py "$ROOT/improved" "$PRIOR" --compact
python3.13 compare.py "$ROOT" "$BINARY" prepare
python3.13 compare.py "$ROOT" "$BINARY" batch
python3.13 adoption.py "$ROOT" replay 0 1 2 3 4 5 6 7 8 9
python3.13 adoption.py "$ROOT" report .
```

For new archives review the test launch arguments and probe classifications independently.
