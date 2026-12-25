# Shorter PostgreSQL aliases for the eight-line basket

**Interleaved p50 improved by 0.55% in six of six reversed pairs.** Batched p50 moved by less than the typical difference between two copies of the same adapter. The bounded statement shrank by 48%, but the end-to-end gain was under half a microsecond. The candidate still trails handwritten C# by 5.67–6.91% at p50 in the matched run and allocates about a third fewer bytes in the native matrix.

## Direct comparison

The [crossover](crossover/summary.json) loads [merged SDK f8a1c7de](https://github.com/cohesivesystems/cohesive/commit/f8a1c7dec7422fbfd4b61134dfa5518fe4b62a10) and [candidate ab38f744](https://github.com/cohesivesystems/cohesive/commit/ab38f744cc238885ff5dac9fcad32735fc566fbe) into the same process. A negative change means lower latency. The two C# columns show the SDK's excess latency relative to the C# reader in that process.

| Schedule | Metric | Baseline vs C# | Candidate vs C# | Candidate vs baseline | Lower in pairs | Identical reader spread |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Batched | p50 | +6.35% | +5.67% | −0.28% | 4/6 | 0.54% |
| Interleaved | p50 | +7.58% | +6.91% | −0.55% | 6/6 | 0.15% |
| Batched | p99 | +8.34% | +7.91% | +0.18% | 3/6 | 2.01% |
| Interleaved | p99 | +6.33% | +6.85% | −1.57% | 5/6 | 0.79% |

Each of 12 processes ran both schedules, all 24 permutations of four readers and 18,432 timed calls per reader per schedule. Every result was checked against the expected order and eight sorted items. The [client](../adapters.patch) loads two independent copies of one revision and one of the other alongside C#. Each of six preparation orders runs twice, reversing which adapter is duplicated and alternating which layout starts. The [identity check](identity.patch) groups compiled artifacts by loaded DLL hash. Replay requires the exact SQL and artifact for that DLL and the same logical definition across builds. The legacy wire labels `rows` and `clone` denote the duplicated build and `integer` denotes the single build.

For each process and schedule, pool calls before computing each reader's quantile. Use the geometric mean of the two identical preparations. The SDK comparison is the median of six geometric means of opposite-layout ratios. The C# columns and absolute changes are medians over the 12 processes. Those summaries have different denominators and need not divide into each other. Identical reader spread is the median ratio of the larger to the smaller duplicate quantile, minus one.

Median p50 differences were −0.37 µs batched and −0.49 µs interleaved. Interleaved p50 improved in either placement. Batched p50 changed sign between placements. Interleaved p99 also changed sign between placements, and its median block-level effect was only −0.21%. There is no consistent tail improvement across schedules.

## Independent checks

| Run | Batched p50 vs C# | Interleaved p50 vs C# | Concise basket bytes | C# bytes | Paired allocation change vs C# |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Baseline shared readers](baseline/shared/summary.json) and [matrix](baseline/concise/summary.json) | +7.85% | +5.98% | 1,891 | 2,844 | −33.56% |
| [Candidate shared readers](candidate/shared/summary.json) and [matrix](candidate/concise/summary.json) | +5.06% | +6.43% | 1,919 | 2,892 | −33.57% |

The shared runs compare concise, explicit and a second explicit reader with C# on one revision at a time. Both nine-case matrices passed the existing regression budgets on both APIs. The short matrix alone gave conflicting latency signals. For example, the concise SDK/C# p50 gap grew from 4.43% to 20.75% while C# p50 moved from 92.8 to 44.4 µs. The [explicit baseline](baseline/explicit/summary.json) and [candidate](candidate/explicit/summary.json) also showed a wider gap. The same-process crossover is the primary estimate of the compiler change.

The [candidate profile](candidate/profile/summary.json) measured +3.47/+4.65 µs total versus C# and +0.54/+2.31 µs for handwritten Npgsql switching to the candidate's SQL, batched/interleaved. All 18 SDK setup plans used both tenant and id in `orders_pkey` with zero discarded rows. These independent phase runs help locate costs but cannot establish the size of the speedup across launches.

## What the baseline isolates

The [baseline profile](baseline/profile/summary.json) uses three fresh Linux processes for each probe. The table shows median paired differences in microseconds over 18 blocks per schedule. A positive difference costs time. The phase clocks run separately from the total-time control, so these medians need not add up.

| Comparison | Batched | Interleaved |
| --- | ---: | ---: |
| SDK versus handwritten C#, p50 | +5.01 | +5.47 |
| Handwritten Npgsql with SDK SQL versus C# SQL, p50 | +2.95 | +3.18 |
| Same SQL switch, inside ExecuteReaderAsync | +2.65 | +2.86 |
| SDK versus handwritten Npgsql on identical SQL, row read | +1.29 | +1.33 |
| Same SQL, result assembly | +0.83 | +1.06 |
| Compact SQL versus generated SQL, four parameters | −1.62 | −2.58 |
| One parameter versus four, fixture literals | −0.93 | −0.99 |
| C# padded to the generated length versus ordinary C# | −0.04 | +1.50 |

Execution was the largest measured component. The [300-character control](../latency/length.patch) won 32 of 36 blocks. It changed query structure as well as length. Padding the 110-character C# statement was inconclusive in batches, and the phase timer includes provider, network and database work. The controls support reducing statement overhead without identifying a particular Npgsql routine or server operation.

## What changed

A projected field such as `shape_entity_bench_order__shape_entity_bench_order__Id` used to repeat the same scope at every level. It becomes `order__Id`. The compiler still tracks qualified identities when two names collide. The decision applies to intermediate names only.

| SQL artifact | Baseline characters | Candidate characters |
| --- | ---: | ---: |
| Basket | 2,380 | 1,160 |
| Detail | 4,331 | 2,042 |
| Bins | 1,112 | 596 |
| Page | 1,111 | 935 |

Compare the [baseline definitions](baseline/explicit/definitions.json) with the [candidate definitions](candidate/explicit/definitions.json). All four logical fingerprints match. Explicit and concise APIs emit identical SQL and artifact fingerprints on each revision. The bounded basket command includes the output wrapper and overflow sentinel. Both builds bind four parameters, use ordinal comparisons plus indexable predicates, preserve the nullable join marker and read at most 65 rows to enforce a 64-row limit. Both readers have a 65,536-byte budget. The [fixture](../../../matrix/Reads.cs) uses a single-connector pool, default resets, automatic preparation, .NET 10.0.13 and PostgreSQL 17.10.

## How to verify

Run from the eval checkout with Python 3.13. Offline replay checks the hashes, definitions, plan evidence, prepared binaries, all timing permutations and every report. The second test also rejects swapped SQL evidence.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k basket_statement
```

For a new collection, point `sdk` at a clone containing both commits and use Docker and .NET 10. The comparison builds its client from the shared outputs, so keep both work directories until it finishes.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
mkdir "$work/results"
for build in baseline candidate; do
    if [ "$build" = baseline ]; then
        revision=f8a1c7dec7422fbfd4b61134dfa5518fe4b62a10
        study=basket-latency
    else
        revision=ab38f744cc238885ff5dac9fcad32735fc566fbe
        study=basket-reader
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
python3.13 -B "$profile" "$work" --study basket-statement --baseline "$work/results" --work "$work/crossover"
```
