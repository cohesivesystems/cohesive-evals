# Allocation cost of typed PostgreSQL pages

**Direct array materialization cut allocations per page by 28%, from 7.67 KB to 5.53 KB.** The paired allocation ratio fell from 3.01× to 2.17× C# in both runs. That closes about 42% of the extra bytes per call. The paired median latency gap was 8.8% before and 8.4–9.7% afterward. These runs establish an allocation saving without a consistent latency improvement.

The [earlier pagination work](../pagination/README.md) removed a sort. This study holds that SQL and its index order fixed. It measures the [standard typed page reader and hand-written Npgsql](../matrix/Reads.cs) against PostgreSQL 17.10 on Linux inside the Docker VM. Each process uses one client, ordinary pooling and a 65,536-byte SDK result limit. The reader returns an array of header records.

The [scalar decoding follow-up](../scalars/README.md) separates text reader acquisition from row buffers and brings allocation to about 1.90× C#.

## Allocation profile

The [diagnostic patch](profile.patch) warms each reader for 2,048 calls and then marks 16,384 reads in an independent process. It preallocates the result slots and checks every page after the second marker. The same four cursors return 8, 3, 0 and 8 rows per cycle. The profiler and the normal timing runs use different builds from the same SDK revisions.

| Diagnostic | C# B/page | SDK B/page | SDK observations B/page | SDK scalar reads B/page | Other SDK B/page | Tick coverage C# / SDK |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [before](before/summary.json) | 2,876 | 7,907 | 2,108 | 1,249 | 4,567 | 100.4% / 100.2% |
| [after](after/summary.json) | 2,865 | 5,654 | 0 | 1,496 | 4,177 | 100.6% / 100.3% |

The [EventPipe analyzer](../cpu/Stacks/AllocationStacks.cs) assigns each weighted allocation tick to the nearest identifiable application or provider frame. The [verifier](../../../../../cohesive_evals/order_details/matrix.py) checks that the two readers used the same diagnostic binaries, confirms the matrix revision and projection selection, and requires the total tick weight to agree with the process counter within 5%. The archives contain aggregate sites and types. A tick represents sampled traffic around an allocation, so it cannot give the exact size of an individual object.

**Intermediate observations** include the PostgreSQL reader’s `Observe` and field enumeration frames plus `ObservationValue` construction. **Scalar reads** include the provider’s scalar decoder, bounded text reader and Npgsql text-reader acquisition. All other sites are grouped separately. Zero sampled bytes means no ticks were attributed to the group. The diagnostic process counters include tracing overhead, so the timing runs below are the reference for bytes per call.

On [b99f030a](https://github.com/cohesivesystems/cohesive/commit/b99f030a942d660b0484ccf3ce16b40be3dba5bf), the SDK built field dictionaries, arrays and iterators to wrap each already-decoded row as an observation. These sites accounted for about 2,108 sampled bytes per page, roughly 42% of the 5,030-byte diagnostic excess over C#. This was the largest identifiable group. Scalar reads accounted for about 1,249 sampled bytes per SDK page.

[751c4ebf](https://github.com/cohesivesystems/cohesive/commit/751c4ebf7b079739d76e109836cc723edfee53ea) binds a constructor once for direct arrays of simple DTOs. It maps serialized names to provider ordinals and checks the entire buffer before constructing any DTO. Rejected rows can still use the general assembler without executing constructors twice. Custom callbacks, unsupported scalar types, custom serializer policies and outer-join presence flags retain canonical assembly. The same provider decoder enforces row limits, UTF-8 budgets and transaction scope.

The new SDK trace attributed no samples to the intermediate observation sites. Scalar reads accounted for approximately 1,496 sampled bytes per page. That group includes required result strings as well as temporary allocations. The trace does not establish how much of that traffic can be removed.

## Uninstrumented results

| Run | B/page C# / SDK | Paired bytes | p50 µs C# / SDK | Paired p50 gap | p99 µs C# / SDK | Paired p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [control](control/summary.json) | 2,552 / 7,674 | 3.01× | 140.2 / 146.4 | +8.8% | 309.3 / 309.3 | +7.0% |
| [native](native/summary.json) | 2,554 / 5,529 | 2.17× | 132.2 / 148.5 | +8.4% | 336.1 / 344.5 | +7.2% |
| [repeat](repeat/summary.json) | 2,551 / 5,528 | 2.17× | 124.9 / 136.9 | +9.7% | 234.5 / 275.5 | +7.7% |

The [matrix protocol](../matrix/README.md#protocol-and-evidence) measures 12 rounds per process after six warmup rounds, alternating SDK and C# batches. Each run uses three fresh processes and databases. The three runs cover 248,832 timed operations across all nine cases, including 27,648 page calls. The diagnostic profiles add 65,536 checked page calls. Absolute values are medians of batch statistics. Each ratio is the median of 36 paired within-round ratios. Batch p99 is sensitive to pauses with 128 calls per batch.

| After | Rows | [Control p50 gap](control/pages.json) | [New p50 gap](native/pages.json) | [Repeat p50 gap](repeat/pages.json) |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 8 | +9.2% | +12.7% | +10.1% |
| 512 | 8 | +12.6% | +12.1% | +10.4% |
| 1,021 | 3 | +5.5% | +10.7% | +6.8% |
| 1,024 | 0 | +4.5% | +3.5% | +10.4% |

The [fresh control](control/inputs.json) pins `b99f030a` and both [new](native/inputs.json) and [repeat](repeat/inputs.json) runs pin `751c4ebf`. Both candidates passed all nine [relative regression checks](../matrix/README.md#regression-checks) against the fresh control and the [historical pagination run](../pagination/native/summary.json). The fresh control itself crossed the historical threshold for update p99 on all three trials. The paired page p99 gap moved from +7.0% to +7.2% and +7.7%. Absolute times varied substantially, including for C#.

The direct bins query also selected the compiled factory. The nested benchmark combines that query with the unchanged sibling reader and application grouping. Its SDK allocation fell from 45,955 to about 36,825 bytes per call, reducing its paired ratio from 2.77× to 2.22×. Direct arrays remain buffered. Provider scalar decoding, row buffers, asynchronous execution and parameter binding still allocate.

## Reproduction

From the evaluation repository root, replay the verified matrix and diagnostic archives with Python 3.13.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
study="$probe/materialization"
python3.13 -B "$probe/order/test_prepared.py" -k materialization
python3.13 -B "$probe/profile_allocations.py" "$study/before" --study materialization --baseline "$study/control"
python3.13 -B "$probe/profile_allocations.py" "$study/after" --study materialization --baseline "$study/native"
for run in control native repeat; do
  python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study matrix
done
```

To collect new runs, use .NET 10, Docker, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both commits. Use a new external work directory for each repeat. The profile exports the exact revision from its matching matrix archive.

```sh
work=$(mktemp -d)
for rev in b99f030a942d660b0484ccf3ce16b40be3dba5bf 751c4ebf7b079739d76e109836cc723edfee53ea; do
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix \
    --revision "$rev" --work "$work/$rev"
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study materialization \
    --baseline "$work/$rev/results" --work "$work/$rev-profile"
done
```
