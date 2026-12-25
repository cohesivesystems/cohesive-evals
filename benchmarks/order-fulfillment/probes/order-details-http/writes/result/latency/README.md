# Insert p99 with typed Npgsql parameters

**The 10.3% insert gap looks like benchmark variability.** The [direct comparison](insert/summary.json) measured #918 at **−0.10% p99 versus the merged SDK** when alternating individual inserts, with three of six pairs faster. Relative to typed C#, the candidate measured +1.80% and the merged SDK +2.09%. We kept [SDK 4fcd7793](https://github.com/cohesivesystems/cohesive/commit/4fcd779365733cd381c56a7ec71344cd12065d38) unchanged. A small difference is still possible.

| Schedule | #918 p99 vs merged | Identical-copy spread | #918 lower | Merged vs typed C# | #918 vs typed C# |
| --- | ---: | ---: | ---: | ---: | ---: |
| Batched | −0.94% | 10.17% | 3/6 pairs | +3.17% | −1.77% |
| Interleaved | −0.10% | 2.34% | 3/6 pairs | +2.09% | +1.80% |

All 12 processes completed **1,769,472 timed inserts**. Median allocations in the batched schedule were 1,911 B on the merged SDK, 1,863 B on #918 and 1,463 B on typed C#. Only the batched schedule measures a single writer between allocation counters. The **48 B saving** held. The remaining 400 B gap is against token-only C#. [Retaining equivalent results](../README.md) is a separate comparison.

## What moved the tail

**Short batches amplify timing differences.** At 128 calls the second-slowest insert determines p99. We divided each process into four non-overlapping windows of 36 batched comparisons, matching the original sample count. The original +10.31% SDK/C# ratio gap recurred or was exceeded in 7 of 72 merged SDK windows and 2 of 72 candidate windows. Identical copies differed by at least that magnitude in 5 of 48 windows. Their largest spread was 14.48%. No identical-copy window reached the larger 19.61% change inferred from the two original matrices. These windows share processes and C# batches. They measure sensitivity to the sample window and are not independent experiments.

**Order and timing matter.** Duplicating the merged SDK yielded a batched +3.11% candidate p99 difference. Duplicating #918 yielded −5.42%. With interleaving those figures were −0.43% and +0.76%. Across reversed pairs the interleaved changes were −2.42%, +1.57%, +0.99%, +0.24%, −0.43% and −0.90%. All pairs are included.

**Slow calls clustered across writers.** With each process's interleaved C# p99 as the common threshold, 3,345 of 7,035 slow SDK inserts (47.5%) shared a four-call cycle with a slow C# insert. Shifting C# by 64 cycles within the same permutation reduced that to 657 (9.3%). The aligned count was higher in all 12 processes. At a fixed 1 ms threshold the counts were 744 and 160. This identifies shared bursts. It cannot identify a specific database, driver or host delay.

| Direct #918 vs merged | 128-call p99 | 3,072-call p99 | P99 outside GC-pause windows | Process p50 |
| --- | ---: | ---: | ---: | ---: |
| Batched | −0.50% | −2.28% | −0.66% | −0.33% |
| Interleaved | −0.21% | +0.19% | −0.43% | −0.04% |

Removing every four-writer permutation containing a GC pause retained 1,537 of 1,728 interleaved permutations. This sensitivity check also showed no consistent candidate slowdown. It does not assign the bursts to GC.

## Native rerun

After the crossover we reran all nine cases with the original typed command-reuse executables and managed assemblies. The [merged](baseline/summary.json) and [candidate](candidate/summary.json) runs used six fresh processes and PostgreSQL databases in total. The additional **165,888 measured operations** passed the existing paired regression checks.

| Write | Merged p99 vs C# | #918 p99 vs C# | Merged SDK B | #918 B | Typed C# B in candidate run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Insert | −2.33% | −0.65% | 1,900 | 1,850 | 1,450 |
| Update | −11.51% | +2.91% | 1,862 | 1,811 | 1,411 |
| Optimistic update | +2.68% | −0.85% | 1,886 | 1,811 | 1,411 |
| Two-row transaction | +10.03% | +10.50% | 4,352 | 4,254 | 2,997 |

The candidate insert p99 ratios by trial were +9.1%, +1.8% and −9.4%. The median over 36 paired rounds was −0.65%. Median SDK allocation fell from 1,899.6 to 1,850.2 B per insert. The crossover and the rerun agree on the allocation saving and show no persistent 10.3% insert penalty.

The rerun also shows variation outside the insert study. The sibling read p99 was +30.19% against C# on #918, with trial ratios of −2.7%, +54.4% and +30.2%. This did not cross the all-three-trial budget. The two-row transaction was about 10% above C# on both revisions. The [sibling read comparison](../siblings/README.md) subsequently measured +8.34% p99 against C# and −0.44% against merged.

## Design

The [original candidate matrix](../candidate/write-typed/summary.json) compared typed command reuse on both sides. C# returns the transaction token. The SDK returns the full snapshot and the client extracts its token. The paired p99 ratios were +30.3%, +12.6% and +3.5% against C# across three trials. The median of the 36 within-round ratios was +10.3%. The [previous SDK](../baseline/write-typed/summary.json) ran in separate processes and measured −7.8% against C#. Dividing those two ratios suggests a 19.6% change, but it also mixes two different C# measurements.

The [write crossover](../../tail/update.patch) applies the original [command reuse](../../commands/reuse.patch) and [typed binding](../typed.patch) to the [insert workload](../../latency/workloads.patch). It uses [merged 739e8ed6](https://github.com/cohesivesystems/cohesive/commit/739e8ed6043ff35b9b7f5c317c697323ad7672bf) and [candidate 4fcd7793](https://github.com/cohesivesystems/cohesive/commit/4fcd779365733cd381c56a7ec71344cd12065d38). Every process loads each SDK and an independent second copy of one revision. The SDKs share a PostgreSQL 17.10 database, Npgsql driver and one-connection pool with optimized C#. Each insert checks out and closes a connection with resets enabled. The driver verifies unique numeric tokens, each inserted row and its returned `xmin`. Every writer also checks atomic rollback with a stale second fence before timing.

Six pairs of fresh Linux processes cover the six SDK preparation orders. Each pair swaps the duplicated SDK, alternating which revision goes first. After two warmups, six blocks run batches of 128 consecutive inserts per writer and six rotate writers after each insert. Every block visits all 24 writer orders, for 18,432 measured calls per writer per schedule per process. These are serial inserts. They do not measure write contention.

The primary interleaved estimate compares the two SDKs while they share the same short periods of database and scheduling activity. We compute nearest-rank p99 separately for each writer over the full schedule in each process. We combine duplicate copies by geometric mean, divide candidate by merged and combine the two opposite placements by geometric mean. The reported direct estimate is the median of the six pair ratios. Identical-copy spread is the median larger/smaller p99 ratio across 12 processes. This spread is descriptive. The comparisons to C# use the median of 12 within-process ratios.

## Reproduction

From the eval root with Python 3.13, verify the archived hashes, shared dependencies, assembly placements, all permutations, diagnostic counters and native repeats.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k write_tail
```

For a fresh run, set `sdk` to a local SDK checkout containing both revisions. Docker and .NET 10 are required. The original collection reused the pinned [typed writer builds](../README.md). Rebuild the pair to create fresh manifests in a separate directory.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
archive="$work/archive"
for name in baseline candidate; do
    if [ "$name" = baseline ]; then
        revision=739e8ed6043ff35b9b7f5c317c697323ad7672bf
    else
        revision=4fcd779365733cd381c56a7ec71344cd12065d38
    fi
    dir="$work/$name"
    mkdir -p "$dir" "$archive/$name"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    cp -R "$dir/explicit/results" "$archive/$name/explicit"
    python3.13 -B "$profile" "$dir/explicit" --study write-typed \
        --baseline "$archive/$name/explicit" --work "$dir/typed"
    cp -R "$dir/typed/results" "$archive/$name/write-typed"
done
python3.13 -B "$profile" "$work" --study typed-insert-tail --baseline "$archive" --work "$work/paired"
for name in baseline candidate; do
    python3.13 -B "$profile" "$work/$name/typed" --study matrix-repeat \
        --baseline "$archive/$name/write-typed" --work "$work/$name/repeat"
done
```
