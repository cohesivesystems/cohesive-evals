# Update p99 under matched PostgreSQL load

**The evidence favors benchmark noise for the earlier 10.8% relative increase in update p99.** I kept [SDK cedac8b4](https://github.com/cohesivesystems/cohesive/commit/cedac8b48859e01b509d1eb3a868e68599480a65). Batched p99 moved +2.62% in the first pass and −1.03% in the reversed pass. The combined +0.79% was smaller than the 5.49% median spread between identical builds. Interleaved p99 fell 1.49%, with the candidate faster in 10 of 12 pairs. A small batched effect is still possible.

The [first pass](matched/summary.json) and [reverse-order pass](reverse/summary.json) checked **3,538,944 timed updates** over 24 fresh Linux processes. Each process included both SDK builds, an independently prepared duplicate and hand-written C#. Positive changes mean higher latency on the candidate.

| Candidate vs baseline | First pass | Reversed | Combined | Candidate faster | Identical-build spread |
| --- | ---: | ---: | ---: | ---: | ---: |
| Batched p99 | +2.62% | −1.03% | +0.79% | 5/12 | 5.49% |
| Interleaved p99 | −2.00% | −1.49% | −1.49% | 10/12 | 1.47% |
| Batched p50 | −0.55% | −0.71% | −0.61% | 10/12 | 0.32% |
| Interleaved p50 | −0.94% | −0.80% | −0.89% | 12/12 | 0.09% |

The allocation saving held. Median batched counters were 5,152 B per update on the baseline, 3,752 B on the candidate and 2,776 B on C#. The separate nine-case matrix also saved 1,400 B per update.

## Why the first result moved

1. **Identical SDK copies could reproduce the alert.** We split each process into four non-overlapping sets of 36 batched permutations. Within each set, we compared each copy’s median p99 ratio to the same C# control, then divided the larger ratio by the smaller. In 6 of 96 sets, identical code differed by at least the original relative change (1.1120 / 1.0040 − 1). The largest spread was 18.10%. These checks share processes and describe variation within this study.
2. **Slow updates clustered across writers.** Using each process’s interleaved C# p99 as a common threshold, 5,335 of 15,037 slow SDK calls (35.5%) shared a four-call cycle with a slow C# update. Shifting C# by 64 cycles within each permutation reduced that count to 826 (5.5%). Alignment exceeded the shifted count in all 24 processes. At a fixed 1 ms threshold the counts were 1,148 and 211 out of 3,702. The calls are serial. This identifies bursts spanning multiple implementations, without isolating database, operating system or driver time.
3. **The batched result depended on which windows were sampled.** In the [first pair’s candidate-duplicated run](matched/first-duplicate-candidate.json.gz), the two copies measured 1.10 and 1.91 ms at batched p99. C# measured 1.72 ms there. Conventional batched p99 ranged from 0.18 to 1.72 ms across the 24 launches. We included every launch.

| Sensitivity check, p99 | First pass | Reversed | Combined | Candidate faster | Identical-build spread |
| --- | ---: | ---: | ---: | ---: | ---: |
| Batched, 128 calls | −0.60% | −0.82% | −0.82% | 9/12 | 13.84% |
| Interleaved, 128 calls | −1.54% | −1.29% | −1.42% | 12/12 | 11.64% |
| Batched, 3,072 calls | +0.64% | −0.89% | −0.40% | 7/12 | 8.06% |
| Interleaved, 3,072 calls | −0.98% | −2.12% | −1.54% | 11/12 | 3.44% |
| Batched, pause-free windows | +11.97% | −0.30% | +0.65% | 5/12 | 7.35% |
| Interleaved, pause-free windows | −1.22% | −1.46% | −1.46% | 10/12 | 1.83% |

The first pass’s batched p99 rose in five of six pairs. Removing GC-pause windows widened the apparent increase to 11.97%. The second pass used the very same binaries and reversed the first layout in each pair. Four of six batched pairs then favored the candidate and the pause-free increase disappeared. These checks retained 2,604 of 3,456 batched windows and 2,598 of 3,456 interleaved windows. They give no consistent evidence that GC caused a regression.

## Uninstrumented native rerun

Between the two matched passes we ran all nine cases on the original, hash-verified concise binaries. Each build used three fresh Linux processes and databases with six warmup rounds and 12 measured rounds. The [baseline](baseline/summary.json) and [candidate](candidate/summary.json) checked **165,888 operations** across the matrix. All nine cases passed the existing relative regression budgets. These are broad checks and have limited sensitivity to small latency changes.

| Workload | Old SDK p99 vs C# | New SDK p99 vs C# | Old SDK bytes vs C# | New SDK bytes vs C# |
| --- | ---: | ---: | ---: | ---: |
| Insert | −2.33% | +7.67% | +84.50% | +34.68% |
| Update | +1.57% | +3.36% | +85.71% | +35.16% |
| Two-row transaction | −2.57% | +13.73% | +91.02% | +42.44% |
| Optimistic update | −1.90% | +1.60% | +79.55% | +32.63% |

The three new SDK update trials were +14.34%, −13.11% and +5.13% at p99 relative to C#. The short update comparison still moved against the candidate. The increase was smaller than the previous +0.40% to +11.20%. The other writes also had higher short-run p99 ratios. We did not run matched tail studies for those operations.

The new SDK allocated **3,747 B per update**, down from 5,147 B, versus 2,772 B in C#. Across the five reads the SDK retained a 34–64% allocation advantage. No test suites ran alongside timed collection in this follow-up.

## Why compare the builds together?

The [original study](../README.md) reduced update allocations but raised the short-batch p99 gap to hand-written C# in three comparisons. The repeat went from +0.4% to +11.2%. Those were separate launches. Pooling 1,536 calls inside each process gave +9.2% before and +9.0% after. A 128-call p99 uses the second-slowest call, and a different burst in either the SDK or the C# batch can change the ratio substantially.

The main question here is whether **the same update on the new SDK takes longer at the tail than on the old SDK**. The primary comparison pools calls by writer within each process and schedule, computes nearest-rank p99, then compares the builds directly. C# provides a separate reference. We keep the original batch statistic and a 3,072-call block statistic as sensitivity checks.

### Controls

- The [client patch](update.patch) invokes the original [write implementation](../../matrix/Writes.cs) on an existing stock row. One serial client uses a common Npgsql data source, one connector, normal pool resets and ordinary PostgreSQL commits. The same table, schema and server are shared within each process. The stale-token rollback check runs on each writer before measurement.
- Each process loads [6340387b](https://github.com/cohesivesystems/cohesive/commit/6340387b7b33778d89fcbd13352556bb567476ac) and [cedac8b4](https://github.com/cohesivesystems/cohesive/commit/cedac8b48859e01b509d1eb3a868e68599480a65) plus an independently prepared copy of one of them. All eight Cohesive assemblies are isolated, including the state projection in `Cohesive.Transitions`. The client hashes the loaded assemblies. Replay compares those digests with the two pinned matrix builds. Hand-written C# stays in the default load context.
- Six preparation orders each run twice. Within each adjacent pair the SDK that occupies the `primary` and `clone` slots swaps with the `single` SDK. The first duplicated revision alternates across pairs. Each launch starts a fresh PostgreSQL 17.10 fixture and Linux .NET 10.0.13 process. Two warmup blocks precede twelve measured blocks, alternating schedules.
- Every block uses all 24 permutations of the four writers. In batched mode each writer gets 128 consecutive updates after its own table reset, as in the original matrix. Interleaved mode resets once, then the four writers take turns for 128 cycles on the same row. All tokens within a window must be unique and numeric. The fixture verifies rows, version and final token after each batch or interleaved window.
- Each schedule supplies 18,432 timed updates per writer per process. Twelve launches × two schedules × four writers × 18,432 calls yield **1,769,472 updates**. These calls share processes and SQL sessions. Each pass contributes six pairs, the units used for comparison. The first pass started with two baseline copies. We decided to run a second pass after seeing the mixed first-pass results. It starts with two candidate copies and reverses the order within every pair, using the same binaries with new processes and databases.

For the repeated SDK we use the geometric mean of its two p99 values. Each pair combines its two candidate/baseline ratios with another geometric mean. Each pass reports the median of six pair ratios. The combined result takes the median of all twelve pair ratios. For the shorter windows we first take the median ratio within the process. The identical-build spread is the median larger/smaller ratio minus one across processes. It describes observed variation and is not a confidence interval. The gaps against C# are separate medians over 12 processes.

GC pause counters cover an entire measured batch or interleaved window, outside the stopwatch for individual calls. The pause-free check removes the whole four-writer permutation if any writer experienced a recorded pause. All primary results include those windows. Only batched counters isolate bytes per writer.

## Reproduce

Run from the eval checkout with Python 3.13. Offline replay verifies the original concise controls, loaded SDK identities, timing order, trial hashes, allocations, pause counters and current matrix budgets.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k update_tail
```

For fresh collection use Docker, .NET 10 and a local Cohesive clone at `$sdk` containing both commits. The code below rebuilds the two matrix clients. Use each fresh build’s own manifests because build paths can affect assembly hashes. The published run reused the archived clients whose digests match [baseline](../baseline/concise/inputs.json) and [candidate](../candidate/concise/inputs.json).

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
for build in baseline candidate; do
    revision=6340387b7b33778d89fcbd13352556bb567476ac
    if [ "$build" = candidate ]; then
        revision=cedac8b48859e01b509d1eb3a868e68599480a65
    fi
    dir="$work/$build"
    mkdir -p "$dir" "$work/inputs/$build"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    python3.13 -B "$profile" "$sdk" --study authoring --baseline "$dir/explicit/results" --work "$dir/concise"
    cp -R "$dir/concise/results" "$work/inputs/$build/concise"
done
python3.13 -B "$profile" "$work" --study update-tail --baseline "$work/inputs" --work "$work/matched"
for build in baseline candidate; do
    python3.13 -B "$profile" "$work/$build/concise" --study matrix-repeat \
        --baseline "$work/inputs/$build/concise" --work "$work/$build/repeat"
done
python3.13 -B "$profile" "$work/matched" --study update-reverse --baseline "$work/inputs" --work "$work/reverse"
```

### Recompute the combined comparison

Run this from the study directory after checking both passes. The raw data include all individual timings and counts, with no filtering of slow processes.

```python
import json
from pathlib import Path
from statistics import median

passes = [json.loads(Path(name, "summary.json").read_text()) for name in ("matched", "reverse")]
for schedule in ("batched", "interleaved"):
    for metric in ("processP99", "processP50", "batchP99", "blockP99", "pauseFreeP99"):
        ratios = [r for run in passes for r in run[schedule][metric]["byPair"].values()]
        spreads = [p[schedule][metric]["duplicateSpread"]
                   for run in passes for p in run["perProcess"].values()]
        print(schedule, metric, median(ratios), sum(r < 1 for r in ratios), median(spreads))

windows = [p for run in passes for p in run["diagnostics"].values()]
for level in ("atCsharpP99", "atOneMs"):
    test = [p["interleaved"][level] for p in windows]
    print(level, {k: sum(w[k] for w in test) for k in ("sdkCalls", "sameCycle", "shifted")})

before, after = [json.loads(Path("..", label, "repeat", "summary.json").read_text())
                 ["cases"]["update"]["p99Us"]["pairedRatio"] for label in ("baseline", "candidate")]
copies = [r for run in windows for r in run["batched"]["matrixDuplicateSpreads"]]
print("duplicate comparisons", len(copies), sum(r >= after / before for r in copies), max(copies))
```
