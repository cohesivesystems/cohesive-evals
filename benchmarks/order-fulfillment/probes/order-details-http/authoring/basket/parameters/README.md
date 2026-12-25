# Two parameters for a bounded basket lookup

**Interleaved p50 fell 0.45% in six of six reversed pairs.** The median absolute saving was 0.35 µs. Batched p50 split three pairs each way and varied less than duplicate readers. The two-parameter reader allocated 33.4% fewer bytes than handwritten C# in the concise matrix. The remaining gap is larger than the time saved by removing redundant binds.

## Same-process results

The [matched study](crossover/summary.json) compares [ab38f744](https://github.com/cohesivesystems/cohesive/commit/ab38f744cc238885ff5dac9fcad32735fc566fbe) with [1db285c6](https://github.com/cohesivesystems/cohesive/commit/1db285c6c0a6d618ebfbee1a30cc1791f255da3b) over 1,769,472 checked calls. Negative changes mean lower latency. The first two percentages in each row are gaps to C# in these same processes. The paired change compares the SDK builds directly.

| Schedule | Metric | Four slots vs C# | Two slots vs C# | Paired change | Two slots lower | Duplicate spread |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Batched | p50 | +5.34% | +5.48% | +0.12% | 3/6 | 0.55% |
| Interleaved | p50 | +10.41% | +9.62% | −0.45% | 6/6 | 0.26% |
| Batched | p99 | +4.44% | +5.38% | −0.91% | 3/6 | 4.25% |
| Interleaved | p99 | +6.84% | +6.62% | −1.19% | 4/6 | 0.69% |

The [previous run](../statement/README.md) measured a 5.67–6.91% p50 gap on the same four-slot SDK. That control measured 5.34–10.41% here. Comparing the new build directly to the previous run would mix changes in the benchmark environment with changes in the compiler. The interleaved paired p50 reduction ranged from 0.24% to 0.62%. The tail results depend on preparation order and measurement window. Interleaved p99 changed sign between duplicate placements, and block p99 moved only −0.07%. There is no consistent p99 win across schedules.

## Other native checks

| Six-process shared-reader study | Batched p50 gap to C# | Interleaved p50 gap | Concise matrix SDK bytes | C# bytes | Paired SDK allocation difference |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Four parameters](baseline/shared/summary.json) · [matrix](baseline/concise/summary.json) | +4.38% | +5.95% | 1,888 | 2,844 | −33.68% |
| [Two parameters](candidate/shared/summary.json) · [matrix](candidate/concise/summary.json) | +5.15% | +6.49% | 1,928 | 2,892 | −33.40% |

The separate shared-reader runs show slightly wider gaps with two parameters. In the shorter nine-case matrices, the concise p50 gap went from 13.67% to 17.74% while C# p50 moved from 99.8 to 44.4 µs. Both the explicit and concise runs passed the existing regression budgets. Allocation counts rose slightly for both readers. This change preserves roughly a third fewer allocated bytes per SDK call. The SDK already reuses the idle Npgsql command, so fewer binds need not save a parameter object per call.

The [two-parameter profile](candidate/profile/summary.json) measured p50 gaps of 3.56 µs batched and 4.80 µs interleaved. Execution accounted for 1.21 and 2.31 µs in the separate clock runs, while row reading accounted for 1.29 and 1.44 µs. All 18 SDK setup plans used both columns of `orders_pkey`, with zero discarded rows. The index condition changed from `tenant = $3` to `tenant = $2` and retained `id = $1`. These profiles locate costs. The matched comparison estimates the effect of the change.

## Isolating the cost

The [four-parameter profile](baseline/profile/summary.json) reruns the prior short-alias compiler on SDK [ab38f744](https://github.com/cohesivesystems/cohesive/commit/ab38f744cc238885ff5dac9fcad32735fc566fbe). Each probe uses three fresh Linux processes and 18 paired blocks per schedule. Differences below are medians in microseconds. Uninstrumented totals and stage timings come from different processes, and marginal medians need not sum to the full gap.

| Eight-line lookup | Batched | Interleaved |
| --- | ---: | ---: |
| SDK p50 minus C# | +3.02 | +5.11 |
| Same handwritten Npgsql reader switching from C# to SDK SQL | +0.15 | +3.54 |
| SDK minus C# inside ExecuteReaderAsync | +1.27 | +2.69 |
| SDK minus C# reading rows | +1.35 | +1.38 |
| SDK minus C# assembling the result | +0.58 | +0.79 |
| Same SQL using two parameters instead of four | −0.60 | −0.54 |
| Substituting a fixture literal for the remaining tenant parameter | −0.22 | −0.27 |
| Handwritten compact lookup retaining four parameters | −0.51 | −1.00 |

Execution was the largest measured gap interleaved. In batches, row reading was slightly larger. The execution timer includes provider work, PostgreSQL, socket delivery and resumption. The [parameter control](../latency/binds.patch) improved p50 in 30/36 blocks by sharing the tenant and replacing a constant Boolean parameter with a fixed true witness. It retains the full join and both comparisons. The [compact control](../latency/length.patch) changed the SQL structure too. These are overlapping effects. The latter would require proving that a different join shape preserves the compiler's contracts.

## Two slots in the compiled lookup

The [new compiler](https://github.com/cohesivesystems/cohesive/commit/1db285c6c0a6d618ebfbee1a30cc1791f255da3b) binds the order id at `$1` and the tenant at `$2`. The previous tenant comparison used `$2` for ordinal equality and `$3` for the index prefilter. Both now reference the same captured text operand. Separately authored literals still receive distinct slots. The right side of the left join selects the fixed predicate `(1 = 1)` in place of `$4`. Missing children still produce SQL NULL. Flattening requires the entire parameter list to match.

Compare the [baseline declarations](baseline/explicit/definitions.json) and [candidate declarations](candidate/explicit/definitions.json). Both APIs must match within a build, and the logical fingerprints must match across builds. The [raw-reader control](two.patch) checks the new parameter shape before executing the exact bounded SQL. Neither SDK build changes the default connection reset, automatic preparation, the 64-row limit with an extra overflow row or the 65,536-byte limit. The matrix checks missing orders, empty collections and stale-write rollback.

## Matched comparison

Each reader uses the same .NET 10.0.13 host, Npgsql pool and PostgreSQL 17.10 fixture within a process. [The isolated client](assemblies.patch) loads **both** the PostgreSQL adapter and its SQL renderer from the selected build. Replay verifies both hashes, the logical query, the complete SQL and the artifact for each reader. The conventional C# arm stays in the default load context.

The [12 launches](crossover/inputs.json) cover six preparation orders. Each order runs twice, swapping which revision is duplicated and alternating the first layout. Readers run all 24 permutations within each block. Each process checks 18,432 timed baskets per reader per schedule. The comparison pools calls before taking each process quantile and represents the duplicated build by the geometric mean of the two independent preparations. It then takes the geometric mean of opposite-layout ratios and reports the median over six pairs. The C# gaps and absolute differences are separate medians over 12 processes. The duplicate spread is the median larger-to-smaller ratio of identical readers minus one.

## Replay and collection
Run from the eval checkout with Python 3.13. Offline replay checks the hashes, definitions, plan evidence, prepared binaries, all timing permutations and every report. Replay also rejects a swapped SQL renderer.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k basket_
```

For a new collection, point `sdk` at a clone containing both commits and use Docker and .NET 10. The comparison builds its client from the shared outputs, so keep both work directories until it finishes.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
mkdir "$work/results"
for build in baseline candidate; do
    if [ "$build" = baseline ]; then
        revision=ab38f744cc238885ff5dac9fcad32735fc566fbe
        study=basket-latency
    else
        revision=1db285c6c0a6d618ebfbee1a30cc1791f255da3b
        study=basket-two-slots
    fi
    dir="$work/$build"
    mkdir "$dir" "$work/results/$build"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    base="$dir/explicit/results"
    for arm in explicit concise; do
        if [ "$arm" = concise ]; then
            python3.13 -B "$profile" "$sdk" --study authoring --baseline "$base" --work "$dir/concise"
        fi
        (
            cd "$dir/$arm"
            mkdir inspect
            cp matrix/*.cs matrix/matrix.csproj inspect/
            cd inspect
            git apply "$probe/authoring/inspect.patch"
            dotnet build -c Release -m:1 -nr:false -p:UseSharedCompilation=false -p:NuGetAudit=false
            dotnet bin/Release/net10.0/matrix.dll > ../results/definitions.json
        )
    done
    python3.13 -B "$profile" "$sdk" --study "$study" --baseline "$base" --work "$dir/profile"
    python3.13 -B "$profile" "$sdk" --study basket-p50 --baseline "$base" --work "$dir/shared"
    for arm in explicit concise profile shared; do
        cp -R "$dir/$arm/results" "$work/results/$build/$arm"
    done
done
python3.13 -B "$profile" "$work" --study basket-parameters --baseline "$work/results" --work "$work/crossover"
```
