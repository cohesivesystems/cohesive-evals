# Sibling reads on the typed writer revision

**The +30.2% p99 result overstates a smaller, repeatable gap to C#.** In the [direct comparison](paired/summary.json), #918's interleaved p99 was **0.44% lower than the merged SDK**. Both revisions trailed C# in all 12 processes. The median gaps were **+8.34% on #918** and **+7.75% on merged**. We found no evidence that typed write binding introduced a read regression and kept [4fcd7793](https://github.com/cohesivesystems/cohesive/commit/4fcd779365733cd381c56a7ec71344cd12065d38) unchanged.

| Schedule | #918 vs merged p99 | Identical-copy spread | #918 lower | Merged vs C# p99 | #918 vs C# p99 | #918 vs C# p50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Interleaved | −0.44% | 1.63% | 4/6 pairs | +7.75% | +8.34% | +17.32% |
| Batched | −0.84% | 5.82% | 4/6 pairs | +13.38% | +13.86% | +13.28% |

Across **1,769,472 checked reads**, the six interleaved pair differences were −0.59%, +1.84%, −0.72%, −0.29%, −2.12% and +0.65%. The direct interleaved p50 difference was −0.08%. Median allocations in single-arm batches were **2,795 B per read on each SDK** versus 7,744 B on C#, a 64% saving. The read allocation advantage predates #918.

## Why the alert moved

The [previous run on merged](../latency/baseline/summary.json) showed +3.16% p99 against C#. The [#918 run](../latency/candidate/summary.json) showed +30.19%. Those runs used different processes. SDK median batch p99 barely moved, from 145.0 to 142.9 µs, while C# dropped from 132.8 to 113.7 µs. These absolute values summarize each arm separately. The original ratios use paired rounds, so dividing the absolute medians cannot reproduce them.

- **Short batches are sensitive to individual delays.** The second-slowest of 128 calls sets p99. In 36-batch windows matching the original sample size, the +30.19% gap against C# recurred in 2 of 72 #918 windows and 1 of 72 merged windows. Identical copies differed by as much as 31.53%. Only 1 of 48 copy comparisons reached the 26.20% change implied by dividing the two old SDK/C# ratios. These windows share processes and C# calls. They illustrate sensitivity and cannot estimate independent probabilities.
- **Slow calls clustered.** Interleaved C# p99 ranged from 195 to 545 µs. Of 8,950 SDK reads at or above their process's C# p99, 2,290 (25.6%) shared a four-call cycle with a slow C# read. Shifting the C# samples by 64 cycles within each permutation reduced that to 234 (2.6%). The aligned count was higher in every process. This shows shared bursts without identifying which part of PostgreSQL, the driver or the host caused them.
- **The conclusion survived excluding GC pauses.** Keeping the 1,300 of 1,728 interleaved permutations with no recorded pause gave a direct p99 difference of −0.29%. The primary estimate includes all calls.

The reversed pairs make a large new SDK regression unlikely. They leave room for small effects. The next performance question is why both revisions take longer than C# to read and assemble the same collections. These timings do not separate query execution, decoding and assembly.

## Native rerun

The exact [#918](candidate/summary.json) and [merged](baseline/summary.json) typed writer matrix binaries ran again in that order, with three fresh Linux processes and databases each. All nine cases passed the paired regression checks and the checks against their respective previous runs. The six additional processes measured **165,888 operations**.

| Operation | Merged p99 vs C# | #918 p99 vs C# | #918 p50 vs C# | #918 B/call | C# B/call in #918 run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Basket | +4.57% | +7.13% | +7.62% | 1,898 | 2,872 |
| Siblings | +13.05% | +7.86% | +12.89% | 2,796 | 7,743 |
| Optional | +5.81% | +9.89% | +6.25% | 1,413 | 2,567 |
| Nested | +8.57% | −8.19% | +7.47% | 9,821 | 16,575 |
| Page | +10.50% | +2.83% | +3.52% | 1,639 | 2,560 |
| Insert | +2.74% | +1.71% | +2.95% | 1,852 | 1,451 |
| Update | +2.26% | −4.39% | −0.80% | 1,811 | 1,412 |
| Two-row transaction | −0.50% | +0.87% | −0.63% | 4,259 | 2,986 |
| Optimistic update | −4.13% | +2.24% | +0.92% | 1,812 | 1,412 |

The three #918 sibling p99 ratios were +7.9%, +8.1% and +8.4% against C#. The median of all 36 round ratios was +7.86%. The SDK retained its [write allocation savings](../README.md). Insert allocations fell from 1,899.6 B on merged to 1,851.6 B on #918. The C# write control returns a token while the SDK retains a full snapshot. Two-row transaction p99 also moved closer to C# on both revisions. These separate launches alone cannot establish an SDK speedup.

## What we measured

We reused the [matrix query and C# reader](../../../matrix/Reads.cs) without changing either implementation. Both fetch a single order with eight lines and three notes in a 24-row join. The [probe](siblings.patch) requires compiled SDK projections. It checks the parent ID, ordered line IDs and quantities, and ordered notes on every result after timing. All four arms share Npgsql, one client, a one-connection pool with normal resets, and one fresh PostgreSQL 17.10 database per Linux process. This measures serial reads.

The [shared harness](../../tail/update.patch) loads each SDK in isolation and loads one of them twice. Both SDKs use the original explicit builds. The only SDK implementation changes in [#918](https://github.com/cohesivesystems/cohesive/pull/918) concern entity and replica writes. Neither writer runs in the timed read comparison. We kept the original write variants for the full native rerun.

Six pairs cover all SDK preparation orders. Each pair reverses which build has the extra copy. Each process runs two warmup blocks and twelve measured blocks, alternating batches of 128 calls with individual calls in rotation. Every block uses all 24 orders of the four arms. That gives 18,432 timed reads per arm per schedule per process. Each process gets equal weight.

For the primary estimate we take nearest-rank p99 over each arm's interleaved calls. We combine identical copies by geometric mean, divide #918 by merged, combine opposite layouts by geometric mean, then take the median across the six pairs. The identical-copy spread is the median larger/smaller p99 ratio over 12 processes. Comparisons to C# are medians of within-process ratios. The original and repeated nine-case matrices use medians of 36 within-round ratios per operation. These are different estimates.

## Reproduction

From the eval root, replay the crossover, the original alert and fresh matrices with Python 3.13.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
archive="$probe/writes/result"
profile="$probe/profile_allocations.py"
python3.13 -B "$profile" "$archive/siblings/paired" --study siblings-tail --baseline "$archive"
python3.13 -B "$probe/order/test_prepared.py" -k sibling_tail -k write_tail
```

To collect fresh data with Docker and .NET 10, first follow the [insert study build instructions](../latency/README.md#reproduction) through the two typed matrix repeats. Keep the same shell, work directory and archive. The repeats provide the comparison point for this study. The published run reused the original binaries.

```sh
mkdir "$archive/latency"
for name in baseline candidate; do
    cp -R "$work/$name/repeat/results" "$archive/latency/$name"
done
python3.13 -B "$profile" "$work" --study siblings-tail \
    --baseline "$archive" --work "$work/sibling-comparison"
for name in candidate baseline; do
    python3.13 -B "$profile" "$work/$name/typed" --study matrix-repeat \
        --baseline "$archive/latency/$name" --work "$work/$name/sibling-repeat"
done
```
