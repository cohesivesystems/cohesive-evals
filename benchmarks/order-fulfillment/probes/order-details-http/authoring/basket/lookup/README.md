# Basket lookup cost on PostgreSQL

**The main cost was a sequential scan of the parent table.** With both key columns available to the planner, the concise basket p50 gap to C# narrowed to 7–8% on the same six-process schedule. Allocation increased about 4%. Tail latency was mixed.

| Median paired p50 gap to C# | [Original](../shared/summary.json) | [Optimized](shared/summary.json) |
| --- | ---: | ---: |
| Concise, batched | +27.96% | **+7.78%** |
| Concise, interleaved | +35.01% | **+7.09%** |
| Explicit controls, batched | +26.96% | +7.50% |
| Explicit controls, interleaved | +35.35% | +7.43% |

The optimized concise reader differed from the mean of two independently prepared explicit readers by −0.04% batched and −0.11% interleaved. Each process still showed a cost relative to C# (4.49–11.22% batched, 6.50–8.01% interleaved). This comparison measures a relative gap. Across runs the absolute batched median increased from 100.02 to 112.43 µs for the SDK and from 76.02 to 104.28 µs for C#. Interleaved medians rose from 101.96 to 113.83 µs and from 75.41 to 107.25 µs respectively. The controlled changes below isolate the cost within the same process.

## Isolating the cost

The [previous crossover](../README.md) found the same basket cost with both authoring styles. The matrix binds repository mappings without opting into schema admission. On [9d946c1b](https://github.com/cohesivesystems/cohesive/commit/9d946c1b3da236e5c9169c131f31640f816b48d5), both root predicates used explicit `C` collation against a default-collated primary key. The executed plans read 1,025 orders and discarded 1,024 for a single basket. The eight-row child table is small enough to scan in every plan.

The [diagnostic](../cost.patch) uses four readers in one process on one resetting connector. The SDK and schema control use the concise API, the same compiled projection, the same 64-row and 65,536-byte limits and the same basket input. The schema control selects the existing `Schema()` compilation policy against the fixture's known deterministic text columns. It does not migrate the database or run schema preparation. It isolates the lookup predicates and is unsuitable as a general workaround for unknown collations.

The raw reader executes the standalone SDK's actual bounded statement and parameters with the hand-written Npgsql materializer. It includes the extra presence column on the wire and ignores it during assembly. C# uses the original short SQL and materializer. Outside timing, the diagnostic matches each warmed prepared statement by its artifact SQL and runs `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) EXECUTE` on that connector. The archives include the bounded statements, full plans and raw timings.

| Median paired p50 gap to C# | Standalone SDK | Raw SDK command | Schema control |
| --- | ---: | ---: | ---: |
| [Original](control/summary.json), batched | +26.26% | +21.84% | +7.25% |
| [Optimized](optimized/summary.json), batched | **+8.03%** | +5.46% | +6.37% |
| Original, interleaved | +23.98% | +17.73% | +9.51% |
| Optimized, interleaved | **+8.91%** | +3.62% | +8.25% |

All three optimized standalone plans used both keys in an index-only scan on `orders_pkey` and discarded zero orders. The schema control retained the same artifact and plan. Its advantage over the standalone SDK shrank to 1.43% batched and 0.43% interleaved. The gaps to C# use C# measured in each block. Its median also moved between builds, from 124 to 93 µs batched and 131 to 102 µs interleaved.

On the original SDK, switching the SDK reader to the schema control reduced paired p50 by 15.05% batched and 12.81% interleaved. It won all 36 blocks. Running the original command with hand-written materialization still left 21.84% and 17.73% gaps. The SDK over that raw control cost 3.61% and 5.25%, including command setup, provider limits, decoding and assembly. These paired medians are separate comparisons and do not add up to a breakdown of each individual request.

[2e143580](https://github.com/cohesivesystems/cohesive/commit/2e143580c052eea0db8a4a5f8c7b0944e2cbb7c3) adds the column's own equality as an indexable predicate for direct non-null text equality when the column lacks admission evidence. Byte-identical strings always satisfy it. The explicit comparison still rejects extra matches on case-insensitive columns. No DDL, collation defaults, joins, ordering rules, provider limits or connection reset policies changed. The runtime input reuses its slot. The second occurrence of the tenant literal gets its own parameter.

## Native matrix

[Explicit](explicit/summary.json) and [matched concise](concise/summary.json) readers produced byte-identical [SQL and fingerprints](explicit/definitions.json) for all four queries on the new SDK. Compared with the previous revision, all four query fingerprints stayed the same and all four SQL statements changed. Both matrices passed the existing p50, p99 and allocation checks against their respective originals. Concise also passed against the new explicit capture.

| Basket | Paired p50 vs C# | Paired p99 vs C# | SDK bytes/read | C# bytes/read |
| --- | ---: | ---: | ---: | ---: |
| [Original explicit](../../reverse/explicit/summary.json) | +19.04% | +10.02% | 5,448 | 2,844 |
| Optimized explicit | +12.31% | +17.84% | 5,671 | 2,856 |
| [Original concise](../../exact/summary.json) | +46.01% | +28.45% | 5,457 | 2,874 |
| Optimized concise | +10.97% | +8.46% | 5,663 | 2,847 |

The extra tenant slot comes with an observed 206–223 additional bytes per basket, about 4%. The two new basket runs still allocate about twice as much as C#. Relative p99 moved in opposite directions across the two comparisons, so these data support a p50 improvement only. Compared with the original concise capture, absolute concise p50 rose from 76.55 to 91.26 µs while C# rose from 51.64 to 86.37 µs. The [prior reruns](../README.md) show why separate matrix processes alone are insufficient to attribute a change.

## Method and limits

All runs used serial calls on Linux in Docker on macOS, .NET 10.0.13 and PostgreSQL 17.10. The four-arm diagnostic runs three independent processes per SDK revision. The authoring crossover runs six on the new revision, as in the previous report. Each process warms two blocks and measures 12, alternating 128-call batches and single-call interleaving. Each block rotates all 24 permutations of four readers, with 128 calls per reader per permutation. Every timed result is checked outside timing against the independently expected eight ordered items. Each reported comparison is the median of ratios of block p50s. The blocks within a process are correlated.

The two diagnostics cover 884,736 timed reads, the repeated authoring crossover covers 884,736 and the two matrices cover 165,888 operations. Each matrix runs three trials with fresh databases and 12 measured rounds. The matrix includes rollback, missing and empty result checks. Comparing separate processes can move the C# reference. Use the within-process controls and plan change for attribution. This workload does not measure HTTP concurrency or establish production p99. The early exploratory profile used the explicit declaration and the original three parameters. The reported diagnostic uses the same concise harness for both revisions and checks the prepared parameter layout.

## Replay

From the eval checkout, run the offline tests with Python 3.13. They verify both SDK revisions against the corresponding explicit declaration, the execution plans, the timing schedules, the matrix gates and the equality of concise and explicit artifacts on the new SDK.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/authoring"
lookup="$root/basket/lookup"
python3.13 -B "$probe/order/test_prepared.py" -k basket
python3.13 -B "$probe/profile_allocations.py" "$lookup/control" --study basket-cost --baseline "$root/reverse/explicit"
python3.13 -B "$probe/profile_allocations.py" "$lookup/optimized" --study basket-cost --baseline "$lookup/explicit"
```

## Collect

Use a Cohesive checkout in `sdk` containing both published revisions, Docker and .NET 10. The inspection patch runs on separate build copies after timing.

```sh
set -e
work=$(mktemp -d)
rev=2e143580c052eea0db8a4a5f8c7b0944e2cbb7c3
profile="$probe/profile_allocations.py"
python3.13 -B "$profile" "$sdk" --study basket-cost --baseline "$root/reverse/explicit" --work "$work/control"
python3.13 -B "$profile" "$sdk" --study matrix --revision "$rev" --baseline "$root/reverse/explicit" --work "$work/explicit"
inspect_matrix() (
    cd "$work/$1"
    mkdir inspect
    cp matrix/*.cs matrix/matrix.csproj inspect/
    cd inspect
    git apply "$root/inspect.patch"
    dotnet build -c Release
    dotnet bin/Release/net10.0/matrix.dll > ../results/definitions.json
)
inspect_matrix explicit
baseline="$work/explicit/results"
python3.13 -B "$profile" "$sdk" --study basket-cost --baseline "$baseline" --work "$work/optimized"
python3.13 -B "$profile" "$sdk" --study authoring --baseline "$baseline" --work "$work/concise"
inspect_matrix concise
cmp "$baseline/definitions.json" "$work/concise/results/definitions.json"
python3.13 -B "$profile" "$sdk" --study basket-p50 --baseline "$baseline" --work "$work/shared"
```
