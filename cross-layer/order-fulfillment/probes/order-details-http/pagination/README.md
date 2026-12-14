# Why an eight-row page scanned 1,024 matches

**The paired median gap to C# fell from 67.9% to 8.4% in both runs.** The workload is the standard single-client [typed PostgreSQL matrix](../matrix/README.md). It alternates hand-written Npgsql and Cohesive against the same table, using a unique integer cursor. It runs entirely inside Linux on the Docker VM. No HTTP server, network route from macOS or leased JSON session participates.

The [typed row follow-up](../materialization/README.md) profiles the remaining allocation gap and measures the direct-array materializer against this revision.

## Native measurements

| Run | C# / SDK p50 µs | Paired p50 gap | C# / SDK p99 µs | Paired p99 gap | SDK / C# bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Control](control/summary.json) `2227de51` | 65.9 / 111.2 | +67.9% | 91.8 / 203.7 | +123.5% | 3.00× |
| [New](native/summary.json) `b99f030a` | 65.9 / 71.1 | +8.4% | 89.1 / 98.7 | +12.5% | 3.00× |
| [Repeat](repeat/summary.json) `b99f030a` | 64.6 / 70.4 | +8.4% | 89.0 / 101.2 | +15.1% | 3.00× |

The page reader still allocates about 7.7 KB per call against 2.6 KB for C#. This change affects SQL ordering. Both versions use the same bounded row decoding and general DTO assembly.

Each run covers three fresh databases and processes, six warmup rounds and 12 timed rounds per process. Each timed batch rotates evenly through four cursor positions. The absolute times are medians of batch percentiles, and the gaps use the median of 36 within-round SDK/C# ratios. The three runs cover 248,832 timed operations across nine cases, including 27,648 checked page calls. Batch p99 uses just 128 calls and is sensitive to pauses.

The [unchanged client](../matrix/Program.cs) starts each batch at invocation 1. Splitting the original measurements by cursor gives 32 calls per cursor per batch. Full pages account for most of the improvement.

| After | Returned | [Control p50 gap](control/pages.json) | [New p50 gap](native/pages.json) | [Repeat p50 gap](repeat/pages.json) |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 8 | +169.3% | +11.4% | +12.3% |
| 512 | 8 | +108.9% | +10.6% | +12.8% |
| 1,021 | 3 | +5.0% | +5.5% | +6.6% |
| 1,024 | 0 | +2.6% | +1.7% | +4.1% |

Both new runs passed all nine [regression checks](../matrix/README.md#regression-checks) against the fresh control. Against the [historical run](../siblings/native/summary.json), basket p50 crossed the threshold on all three runs including the unchanged revision. Sibling p99 crossed it on both new runs and sibling p50 on the repeat. Sibling p99 ratios were 1.46× in the fresh control and 1.48× and 1.49× after the change. These queries have no page order. We retained all trials and used the original thresholds.

## What PostgreSQL did

The [original SDK](https://github.com/cohesivesystems/cohesive/commit/2227de51062189a93278b489ff1c0bfbae06d900) requested `ORDER BY number ASC NULLS FIRST` throughout the generated SQL. The ordinary unique B-tree supplies ascending order with nulls last. Although `orders.number` is required, the different placement introduced a sort below the limit. PostgreSQL had to read all matching rows to find the first eight.

[The compiler change](https://github.com/cohesivesystems/cohesive/commit/b99f030a942d660b0484ccf3ce16b40be3dba5bf) uses the index-compatible physical order only when the key is required, non-null and independent of outer-join presence. Nullable keys retain the requested placement. Keyset comparisons still use the logical null placement because a continuation can itself be null. The benchmark uses a greater-than filter followed by `OrderBy` and `Take(8)`. Schema, indexes, data, bindings, reader budget and DTO code are unchanged.

## Controlled SQL replay

The [diagnostic client](profile.patch) captures the generated and hand-written commands once through Npgsql tracing and checks the parameter values. It replays two versions of the same generated statement with identical bindings, typed getters and DTO construction. Only the physical null placement differs. Four rotating labels include the actual SDK and C# calls alongside both SQL replays. Each diagnostic checks 6,144 timed responses after four warmup rounds and inspects each prepared statement with `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)` on the same pooled connection. Each diagnostic uses a fresh build and database. These timings stay separate from the matrix.

| After | Matches scanned first / last | Before SDK change, replay p50 µs first / last | Paired time saved | After SDK change, replay p50 µs first / last | Paired time saved |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 1,024 / 8 | 215.8 / 105.5 | 52.9% | 191.2 / 81.8 | 57.2% |
| 512 | 512 / 8 | 171.3 / 102.9 | 39.8% | 148.4 / 81.4 | 44.5% |
| 1,021 | 3 / 3 | 105.8 / 99.5 | 3.3% | 68.4 / 67.6 | 1.5% |
| 1,024 | 0 / 0 | 99.2 / 91.8 | 1.1% | 62.7 / 62.1 | 0.2% |

Here first and last mean `NULLS FIRST` and `NULLS LAST`. Both full pages favored `NULLS LAST` in all 12 paired rounds in each capture. The SQL-only controls hold decoding and construction constant. They isolate the dominant sort cost without assigning an exact fraction of the remaining gap to any client-side stage.

Scan counts are qualifying rows emitted by the index scan. With the old ordering PostgreSQL also filtered out a row for another tenant. The two end cursors reach the same extra row even on the optimized path. The [before](before/summary.json) and [after](after/summary.json) captures include every cursor. Both identify the same SQL pair. The new SDK emits exactly the old diagnostic’s `NULLS LAST` variant. The [tests](../order/test_prepared.py) check that the two full pages stop at eight rows with no sort, just as C# does.

## Reproduce

From the eval repository root, use Python 3.13 for offline replay.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
study="$probe/pagination"
python3.13 -B "$probe/order/test_prepared.py" -k pagination
python3.13 -B "$probe/profile_allocations.py" "$study/before" --study pagination --baseline "$study/control"
python3.13 -B "$probe/profile_allocations.py" "$study/after" --study pagination --baseline "$study/native"
for run in native repeat; do
  python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study matrix --baseline "$study/control"
done
```

For fresh measurements, use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout with the two commits. Each diagnostic exports its matching matrix revision. Repeat in a fresh directory for an independent run.

```sh
work=$(mktemp -d)
for rev in 2227de51062189a93278b489ff1c0bfbae06d900 b99f030a942d660b0484ccf3ce16b40be3dba5bf; do
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix \
    --revision "$rev" --work "$work/$rev"
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study pagination \
    --baseline "$work/$rev/results" --work "$work/$rev-profile"
done
```
