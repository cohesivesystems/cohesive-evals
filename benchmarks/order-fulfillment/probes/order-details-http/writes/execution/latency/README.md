# Two-row transaction p99 with pooled mapped writes

**The 7–9% p99 gap to optimized C# did not reproduce as a regression in [#906](https://github.com/cohesivesystems/cohesive/pull/906).** In the [direct comparison](transaction/summary.json), interleaving transactions put #906 **0.62% above the merged SDK** and **1.36% above optimized C#**. Two independent copies of the same SDK differed by 1.94% at p99. We kept the SDK unchanged. A smaller cost is still possible.

| Schedule | #906 p99 vs merged | Identical-copy spread | #906 lower | Merged vs C# | #906 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: |
| Batched | +0.25% | 12.94% | 3/6 pairs | −0.04% | +1.11% |
| Interleaved | +0.62% | 1.94% | 2/6 pairs | +0.36% | +1.36% |

The interleaved comparison is more informative here because all four writers experience nearly the same bursts. Across six reversed pairs the direct p99 changes were +0.67%, −0.90%, +2.23%, +1.69%, −1.73% and +0.57%. The batched changes ranged from −22% to +59%. We included every launch.

## What moved the tail

**Short batches were sensitive to bursts.** We split the batched schedule into windows of 36 comparisons, matching the original matrix sample count. For each writer we took the median of its within-batch p99 ratios to C#. The merged SDK exceeded C# by at least 7% in 4 of 72 windows and #906 did so in 3 of 72. Across 48 windows where we compared identical copies, 5 showed at least 7% spread and 24 reached the original matched run's 3.05% relative change between SDK/C# ratios. Those windows share processes and C# observations. They describe the size of the variation. They cannot estimate the probability of three successive runs.

**Slow calls clustered across writers.** Using each process's interleaved C# p99 as a common threshold, 3,314 of 6,788 slow SDK transactions (48.8%) shared a four-call cycle with a slow C# transaction. Shifting the C# series by 64 cycles within the same permutation reduced that to 518 (7.6%). The aligned count was higher in all 12 processes. At 1 ms the counts were 4,435 vs 2,195. This points to shared periods of elevated latency. These measurements cannot distinguish database, driver or host delays.

**A small effect remains plausible.** #906 was slower in four interleaved pairs. Removing entire permutations containing a GC pause left 1,286 of 1,728 interleaved permutations and a +0.11% p99 difference, split three pairs each way. This sensitivity check cannot isolate a GC effect. The data do not establish exact parity.

| Direct #906 vs merged SDK | 128-call p99 | 3,072-call p99 | P99 outside GC-pause windows | Process p50 |
| --- | ---: | ---: | ---: | ---: |
| Batched | +0.97% | +1.88% | +2.11% | +0.25% |
| Interleaved | +0.67% | +0.69% | +0.11% | +0.06% |

The crossover checked 1,769,472 transactions. Batched allocation counters measured 4,664 B on the merged SDK, 4,355 B on #906 and 3,103 B on optimized C#. That preserves about **308 B per two-row transaction** before rounding. Interleaved counters cover all writers together and cannot attribute bytes to an individual writer.

## Native rerun

After the crossover, we reran all nine cases on the same [merged](baseline/summary.json) and [candidate](candidate/summary.json) command-reuse executables. All managed hashes matched the original archives. The six new processes and databases contributed another 165,888 measured operations. All nine cases passed the existing paired regression budgets. These short-batch ratios are from separate launches.

| Write | Merged p99 vs C# | #906 p99 vs C# | Merged SDK B | #906 B | Optimized C# B in candidate run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Insert | −3.30% | −4.35% | 2,052 | 1,900 | 1,500 |
| Update | +9.05% | +4.15% | 2,013 | 1,860 | 1,460 |
| Optimistic update | +5.11% | −4.29% | 2,036 | 1,884 | 1,484 |
| Two-row transaction | +2.49% | +2.27% | 4,644 | 4,352 | 3,077 |

Transaction p99 moved back near the merged SDK's relative result. SDK allocation fell by **292 B per pair**. The excess over optimized C# fell from 1,576 B to 1,275 B per pair. It remained about 400 B per single write. Byte figures are medians of arm counters rounded independently. Ratios are medians of paired within-round ratios.

## Design and checks

The [original matrix](../README.md) reported candidate p99 gaps of +8.6%, +8.1% and +7.0% against optimized C#. The merged SDK's gaps were +5.4%, −2.4% and −0.3%. Each ratio compared 36 batches of 128 transactions per implementation, with the two SDK revisions in **different processes**. At that batch size nearest-rank p99 is the second-slowest call. A change in the C# denominator can move that ratio without any change to the SDK.

We used the [write crossover](../../tail/update.patch) with the [matched C# writer](../../commands/reuse.patch), [shared workload driver](../../latency/workloads.patch) and [transaction selector](transaction.patch). Each process runs [merged ff6f99dc](https://github.com/cohesivesystems/cohesive/commit/ff6f99dc09f2a23e291cb5216a4d98ea429ffcdb), [#906 cad33ce5](https://github.com/cohesivesystems/cohesive/commit/cad33ce532133a09dea8aa03f3c79c411cd0b759), an independently loaded copy of one of those SDKs and optimized C#. They share Npgsql, PostgreSQL 17.10 and a one-connection pool with normal resets. Each writer upserts both rows and commits one transaction. The driver checks rollback on a stale second fence, distinct transaction IDs, and both rows' contents and final `xmin`. Each SDK load is checked against its original assembly hashes.

Six pairs of fresh Linux processes cover all SDK preparation orders. The second launch of a pair exchanges which SDK is duplicated. The first placement alternates across pairs. Each launch has two warmup blocks followed by six batched and six interleaved blocks. Each block covers all 24 writer orders. In a batch one writer runs 128 calls consecutively. Interleaving rotates after every transaction. All calls are serial. This study does not measure concurrent writers.

For each schedule each writer has 18,432 timed transactions per process. We compute p99 over those calls, combine duplicate p99s by geometric mean, then divide candidate by baseline. Each pair combines its opposite placements by geometric mean. The estimate is the median of the six pair ratios. The identical-copy comparison is the median larger/smaller p99 ratio in the 12 processes. It describes variability and is not a confidence interval. Ratios against C# are medians of 12 within-process comparisons and need not divide to the direct SDK estimate.

## Replay

From the eval root with Python 3.13, verify the raw trial hashes, SDK placement, permutations, per-arm timings, summaries and native repeats.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k write_tail
```

For a new run use Docker and .NET 10. Set `sdk` to a Cohesive checkout containing both commits. The measurement above used the original matrix binaries. Rebuild from the pinned revisions to generate a fresh pair of archives with their own manifests.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
archive="$work/archive"
for name in baseline candidate; do
    if [ "$name" = baseline ]; then
        revision=ff6f99dc09f2a23e291cb5216a4d98ea429ffcdb
    else
        revision=cad33ce532133a09dea8aa03f3c79c411cd0b759
    fi
    dir="$work/$name"
    mkdir -p "$dir" "$archive/$name"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    cp -R "$dir/explicit/results" "$archive/$name/explicit"
    python3.13 -B "$profile" "$dir/explicit" --study write-reuse \
        --baseline "$archive/$name/explicit" --work "$dir/matched"
    cp -R "$dir/matched/results" "$archive/$name/matched"
done
python3.13 -B "$profile" "$work" --study transaction-tail --baseline "$archive" --work "$work/paired"
for name in baseline candidate; do
    python3.13 -B "$profile" "$work/$name/matched" --study matrix-repeat \
        --baseline "$archive/$name/matched" --work "$work/$name/repeat"
done
```
