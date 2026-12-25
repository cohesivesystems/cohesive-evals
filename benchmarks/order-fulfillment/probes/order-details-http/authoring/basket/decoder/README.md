# Bounded basket row decoding

**The read gap to conventional C# narrowed by 0.19–0.25 µs in separate phase profiles. The concise reader kept its 33.6% allocation advantage.** This comparison isolates [Cohesive #868](https://github.com/cohesivesystems/cohesive/pull/868) after the [two-parameter change](../parameters/README.md), with SQL held fixed.

In [12 matched processes](crossover/summary.json), 1,769,472 checked calls showed no clear end-to-end win. Batched p50 rose 0.24% and interleaved p50 fell 0.17%. The corresponding spreads between identical readers were 0.62% and 0.27%. The new reader was slower at batched p99 in five of six pairs and faster in five of six interleaved pairs. Both changes were small relative to the spread.

| Schedule and metric | Old gap to C# | New gap to C# | Paired change | Faster pairs | Identical-reader spread |
| --- | ---: | ---: | ---: | ---: | ---: |
| Batched p50 | +5.27% | +5.56% | +0.24% | 2/6 | 0.62% |
| Interleaved p50 | +6.88% | +6.64% | −0.17% | 4/6 | 0.27% |
| Batched p99 | +6.38% | +7.90% | +0.55% | 1/6 | 2.39% |
| Interleaved p99 | +6.60% | +6.32% | −0.25% | 5/6 | 1.06% |

Across the 12 processes, median p50 differences were +0.05 µs batched and −0.17 µs interleaved. Batched p99 is worth watching. Its direction flipped depending on which build was duplicated (+1.82% duplicating the baseline and −0.16% duplicating the candidate). Duplicate spread describes variation between controls. It does not establish statistical significance. The paired changes, gaps to C# and time differences are summarized independently.

## What costs time in the row loop?

With [1db285c6](https://github.com/cohesivesystems/cohesive/commit/1db285c6c0a6d618ebfbee1a30cc1791f255da3b), reading one eight-line basket took [1.333 µs more than C# in batches and 1.396 µs more when interleaved](baseline/profile/summary.json). Against handwritten Npgsql executing the exact SDK SQL, the gaps were still 1.271 and 1.292 µs. The timer starts just after `ExecuteReaderAsync` completes and ends after consuming the rows. It includes provider transfers, decoding and row storage. Result assembly is timed separately.

The [controls](controls/summary.json) isolate where that time goes. Three fresh Linux processes per experiment checked 1,327,104 baskets in total. Each process runs one request at a time. The client selects the arm before the clock starts and checks the returned order and sorted children. The same compiled projection and two-parameter SQL run in every arm. The table shows median differences in read time in µs, with the number of faster blocks out of 18 in parentheses. Each row compares against the SDK in its own experiment unless indicated.

| Diagnostic substitution | Batched | Interleaved |
| --- | ---: | ---: |
| [Fields](fields.patch) · typed text getter | −0.250 (16) | −0.083 (13) |
| Typed integer getter | −0.208 (16) | −0.126 (17) |
| Typed Boolean marker getter | −0.166 (15) | −0.072 (15) |
| [Transfer](transfer.patch) · synchronous text stream read | −0.084 (16) | −0.041 (12) |
| Copy UTF-8 with `GetBytes` into the same scratch buffer | −0.479 (18) | −0.355 (18) |
| Typed text getter repeated | −0.229 (18) | +0.022 (6) |
| [Loop](loop.patch) · typed getters for all scalars, asynchronous headers | −1.000 (18) | −1.844 (18) |
| Call those getters directly in the row loop vs wrapped getters | −0.209 (18) | −0.333 (18) |
| Then switch the null headers to synchronous vs direct getters | 0.000 (8) | 0.000 (7) |

**Fetching scalar values dominated the row cost.** The strongest single-field change bypassed the text stream while retaining the same UTF-8 decoder, charging and string reuse. It saved 0.396 and 0.334 µs even relative to synchronous stream reads. The getter experiments also change conversion and reuse. The controls overlap, and timings from separate processes cannot be added or treated as a predicted speedup.

The [field and transfer controls](decode.patch) and [loop controls](loop-clock.patch) run only on instrumented exports. A synchronous payload copy can block when the field crosses a network buffer, and `GetString` can allocate before enforcing a byte limit. Both stay out of the SDK.

## What changed in the SDK?

[Commit b48fbe7c](https://github.com/cohesivesystems/cohesive/commit/b48fbe7c64e8714f5f866e62f18c86d2b311b9f3) removes the per-field result handoff for all scalar types. Completed transfers write directly into the leased row. An incomplete header or payload resumes at the pending ordinal. The Boolean join marker uses a typed asynchronous getter and cached values after charging one byte.

Bounded reads retain sequential access and asynchronous payload transfers. Short text still uses the charged UTF-8 scratch buffer, including a fresh charge for each repeated parent key. Large fields retain the streaming path. Both builds use a 64-row limit plus overflow detection, a 65,536-byte budget and normal connection resets. Replay checks that both builds produced identical query definitions, SQL, parameter lists and artifact fingerprints. The SDK plans in the profiles and controls used both `tenant` and `id` in `orders_pkey` and discarded zero rows.

## Separate native runs

[Baseline profile](baseline/profile/summary.json) · [Candidate profile](candidate/profile/summary.json) · [Candidate concise matrix](candidate/concise/summary.json) · [Candidate shared process](candidate/shared/summary.json)

| Median read phase in µs | Batched before | Batched after | Interleaved before | Interleaved after |
| --- | ---: | ---: | ---: | ---: |
| SDK | 2.042 | 1.667 | 2.146 | 1.875 |
| Conventional C# | 0.709 | 0.625 | 0.750 | 0.666 |
| SDK minus C# | +1.333 | +1.082 | +1.396 | +1.208 |
| SDK minus handwritten reader on SDK SQL | +1.271 | +1.041 | +1.292 | +1.125 |

The extra read time fell by 0.25 and 0.19 µs. Both readers sped up across launches. Each difference is a median of within-block differences and can differ from subtracting the columns. The phase profiles use separate processes for each build. The matched comparison above gives the stronger evidence for end-to-end latency.

The interleaved execution gap to C# grew from 1.89 to 2.60 µs despite identical SDK SQL. The handwritten reader executing SDK SQL also spent 2.92 µs longer than C# in that phase on the second run. That clock includes PostgreSQL, delivery and resumption. The timings alone cannot isolate those costs.

In the [baseline](baseline/shared/summary.json) and candidate shared runs, concise p50 was within 0.13% of the two explicit controls. The gaps to C# were 5.93% and 5.40% on the baseline, then 4.22% and 5.56% on the candidate, batched then interleaved. The short concise matrix measured wider p50 gaps of 12.99% and 18.78% across those two runs. All nine cases passed the existing regression checks.

The [original concise matrix](baseline/concise/summary.json) measured 1,895 SDK bytes against 2,856 C# bytes per basket (33.6% less). The new reader used about 1,917 against 2,885 (33.6% less). These are process allocation measurements. The relative saving held while absolute counts varied for both readers.

## Matched comparison

Each reader uses the same .NET 10.0.13 host, Npgsql pool and PostgreSQL 17.10 fixture within a process. [The isolated client](../parameters/assemblies.patch) loads **both** the PostgreSQL adapter and its SQL renderer from the selected build. Replay verifies both hashes, the logical query, the complete SQL and the artifact for each reader. The conventional C# arm stays in the default load context.

The [12 launches](crossover/inputs.json) cover six preparation orders. Each order runs twice, swapping which revision is duplicated and alternating the first layout. Readers run all 24 permutations within each block. Each process checks 18,432 timed baskets per reader per schedule. The comparison pools calls before taking each process quantile and represents the duplicated build by the geometric mean of the two independent preparations. It then takes the geometric mean of opposite-layout ratios and reports the median over six pairs. The C# gaps and absolute differences are separate medians over 12 processes. The duplicate spread is the median larger-to-smaller ratio of identical readers minus one.

## Replay and collection
Run from the eval checkout with Python 3.13. Offline replay checks the hashes, definitions, plan evidence, prepared binaries, all timing permutations and every report. The decoder comparison rejects any change to the SQL or artifact, including the earlier two-slot experiment.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k basket_decoder
```

For a new collection, point `sdk` at a clone containing both commits and use Docker and .NET 10. The comparison builds its client from the shared outputs, so keep both work directories until it finishes.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
mkdir "$work/results"
for build in baseline candidate; do
    if [ "$build" = baseline ]; then
        revision=1db285c6c0a6d618ebfbee1a30cc1791f255da3b
        set --
    else
        revision=b48fbe7c64e8714f5f866e62f18c86d2b311b9f3
        set -- --baseline "$work/results/baseline/explicit"
    fi
    dir="$work/$build"
    mkdir "$dir" "$work/results/$build"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" "$@" --work "$dir/explicit"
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
    python3.13 -B "$profile" "$sdk" --study basket-p50 --baseline "$base" --work "$dir/shared"
    python3.13 -B "$profile" "$sdk" --study basket-two-slots --baseline "$base" --work "$dir/profile"
    for arm in explicit concise profile shared; do
        cp -R "$dir/$arm/results" "$work/results/$build/$arm"
    done
done
python3.13 -B "$profile" "$sdk" --study basket-decoder --baseline "$work/results/baseline/explicit" --work "$work/controls"
python3.13 -B "$profile" "$work" --study basket-decoder-adapters --baseline "$work/results" --work "$work/crossover"
```
