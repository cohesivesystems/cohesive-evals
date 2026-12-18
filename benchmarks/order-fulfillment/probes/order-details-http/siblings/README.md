# Buffered reads with sibling collections

The [declared-index study](join/README.md) compares ordinary and C indexes with heap scans on populated tables. The [sibling cost profile](cost/README.md) separates PostgreSQL execution, decoding and assembly on the merged typed writer revision. The results below describe the earlier buffered reader.

The query joins eight order lines to three notes. Both implementations turn 24 rows into the same parent and two independently ordered lists. The [original baseline](../matrix/README.md) used the general assembler for this query. This follow-up isolates two changes in [Cohesive #686](https://github.com/cohesivesystems/cohesive/pull/686) using the same [typed query and C# control](../matrix/Reads.cs).

1. [0373899e](https://github.com/cohesivesystems/cohesive/commit/0373899e2080ae27371dc3800c9be97a42eb32f3) binds a compiled factory for each sibling. It reuses one sort buffer, rejects conflicting copies within each collection and waits for every collection to pass before invoking constructors. Explicit numeric ordering retains canonical assembly. Streaming and direct JSON still require a single collection.
2. [2227de51](https://github.com/cohesivesystems/cohesive/commit/2227de51062189a93278b489ff1c0bfbae06d900) constructs short text from a single pooled character buffer. The bounded reader counts ASCII directly and uses the strict incremental encoder from the first non-ASCII chunk through the final flush. The same cumulative UTF-8 budget applies.

**The two changes cut SDK allocations by 77.3%, from 87.9 KB to 19.9 KB per call.** The final reader allocated 2.57× as much as C# in both runs. The median latency gap was 43.1% and 41.9%. The page query had the largest remaining paired median gap at this revision. The [pagination study](../pagination/README.md) isolates the cause and verifies the fix.

## Sibling results

| Run | p50 C# / SDK µs | Paired p50 | p99 C# / SDK µs | Paired p99 | B/call C# / SDK | Paired bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [control](control/summary.json) `060e7db1` | 68.8 / 140.4 | +110.4% | 103.5 / 223.1 | +112.9% | 7,746 / 87,915 | 11.35× |
| [projection](projection/summary.json) `0373899e` | 72.7 / 121.2 | +68.1% | 120.9 / 168.2 | +48.3% | 7,744 / 32,011 | 4.13× |
| [projection-repeat](projection-repeat/summary.json) `0373899e` | 70.1 / 119.4 | +69.9% | 105.0 / 161.1 | +49.5% | 7,746 / 32,009 | 4.13× |
| [native](native/summary.json) `2227de51` | 106.5 / 140.3 | +43.1% | 256.3 / 276.9 | +13.1% | 7,744 / 19,916 | 2.57× |
| [repeat](repeat/summary.json) `2227de51` | 103.6 / 147.6 | +41.9% | 259.9 / 294.3 | +22.9% | 7,740 / 19,918 | 2.57× |

Each row covers three isolated Linux processes against PostgreSQL 17.10. The nine-case [protocol](../matrix/README.md#protocol-and-evidence) uses six warmup rounds and 12 timed rounds per process. Each reader executes 128 sequential calls per batch. The five runs include 414,720 timed operations across all cases, including 46,080 sibling calls. The C# and SDK paths alternate within each round. Each reported ratio is the median of 36 within-round SDK/C# ratios. Absolute times and byte counts are medians of the separate batches. The runs use one client with ordinary pooling. The [32-client HTTP study](../pooling/README.md) exercises a different path.

Latency varied across processes. The old SDK measured 140.4 µs in the fresh control, compared with 140.3 and 147.6 µs on the final revision. C# moved from 68.8 to 106.5 and 103.6 µs. The relative gap narrowed, but the runs do not establish an absolute latency improvement. Paired p99 also moved in the SDK’s favor while absolute p99 rose. With only 128 calls per batch, tail estimates are sensitive to a handful of slow calls. The original warmed runs measured +72.7% and +80.4% paired median latency on the same old SDK. The allocation ratios were stable across all three control runs.

## Allocation evidence

| Capture | B/call | Assembly share | Bounded text share | Coverage |
| --- | ---: | ---: | ---: | ---: |
| [control](control/profile.json) | 87,867 | 58.9% | 16.3% | 100.1% |
| [projection](projection/profile.json) | 32,148 | 0.0% | 46.0% | 100.1% |
| [native](native/profile.json) | 20,016 | 0.0% | 11.5% | 100.1% |

The [diagnostic patch](profile.patch) adds a separate client mode in a fresh export of the SDK revision from the corresponding timed manifest. It warms up 2,048 calls, marks 16,384 SDK reads and checks every returned value after the second marker. The results array is allocated before counting. The [stack analyzer](../cpu/Stacks/AllocationStacks.cs) rejects dropped events and missing boundaries. It aggregates weighted allocation ticks by type and nearest application or provider frame. Assembly combines frames under `ObservationValue` and `NestedQueryResultAssembler`. Text counts `PostgresNpgsqlBoundedResult.ReadTextAsync`. Coverage compares total sample weight to the process allocation counter. These are sampled shares of allocation traffic. They cannot measure CPU cost or establish the cause of individual p99 events. The profiles retain aggregate sites and separate diagnostic binary hashes. No profiler ran in the timed matrix.

## Other operations and regression checks

| Operation | Control p50 gap | Final p50 gap | Repeat p50 gap | Control bytes | Final bytes | Repeat bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| basket | +59.1% | +23.2% | +33.6% | 3.57× | 2.68× | 2.68× |
| siblings | +110.4% | +43.1% | +41.9% | 11.35× | 2.57× | 2.57× |
| optional | +34.3% | +30.8% | +31.5% | 3.62× | 1.74× | 1.74× |
| nested | +63.3% | +35.0% | +28.4% | 7.44× | 2.77× | 2.77× |
| page | +66.2% | +68.6% | +66.6% | 3.62× | 3.00× | 3.01× |
| insert | -5.1% | +1.9% | +3.2% | 1.85× | 1.84× | 1.85× |
| update | +2.5% | +4.9% | -6.0% | 1.86× | 1.86× | 1.86× |
| transaction | +3.2% | +6.4% | +5.4% | 1.91× | 1.92× | 1.92× |
| optimistic | +1.8% | +3.3% | +2.8% | 1.80× | 1.79× | 1.79× |

The collection order was projection, projection-repeat, control, native and repeat. The first projection run triggered the [historical regression check](../matrix/README.md#regression-checks) for basket p99 and the second for page p99. The subsequent old-SDK control itself crossed historical thresholds for basket and sibling p50 and nested and page p99. All four candidate runs passed against the fresh control. Both final runs also passed against the original historical baseline. No thresholds or trials were removed.

The page query still uses the general flat row path. Its paired median gap stayed close to 67% while bytes fell to roughly 3× C#. Profiling page execution and flat row materialization separately would help distinguish server cost from decoding. The earlier alerts and shifts in C# latency warrant alternating SDK revisions under the same load before making claims about absolute latency.

## Reproduction

Run from the eval repository root with Python 3.13. Each archive has its own input hashes, compressed observations and summary. The tests verify the reader selection, replay all five matrices and check the three profiles against the matching revision and independent counters.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
study="$probe/siblings"
python3.13 -B "$probe/order/test_prepared.py" -k sibling
for run in control projection native; do
  python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study siblings --baseline "$study/$run"
done
```

With Docker, .NET 10, the [pinned images](native/inputs.json) and an SDK checkout containing all three commits, set `COHESIVE_SDK` and run the following. Each fresh matrix exports only the requested commit. For a repeat, choose a fresh work directory.

```sh
work=$(mktemp -d)
for run in control projection native; do
  revision=$(python3.13 -c 'import json, sys; print(json.load(open(sys.argv[1]))["sdk"])' "$study/$run/inputs.json")
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix \
    --revision "$revision" --work "$work/$run"
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study siblings \
    --baseline "$work/$run/results" --work "$work/$run-profile"
done
python3.13 -B "$probe/profile_allocations.py" "$work/native/results" --study matrix \
  --baseline "$work/control/results"
```
