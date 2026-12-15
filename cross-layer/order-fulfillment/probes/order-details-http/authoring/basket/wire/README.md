# Bounded basket wire projection

**Interleaved basket p50 fell 0.90% (0.64 µs) and batched p50 fell 0.70% (0.50 µs).** The narrower PostgreSQL command won all six pairs in each schedule. The concise reader allocated 1,873 bytes per basket versus 2,848 for conventional C#, a 34.3% saving.

The [matched comparison](crossover/summary.json) checked 1,769,472 baskets across 12 native Linux processes. Each process ran both SDK builds (`f553d5ca` and `6340387b`) and conventional C# against the same PostgreSQL fixture.

| Schedule and metric | Before vs C# | After vs C# | Paired change | New build faster | Identical-reader spread |
| --- | ---: | ---: | ---: | ---: | ---: |
| Interleaved p50 | +5.70% | +4.79% | −0.90% | 6/6 | 0.12% |
| Batched p50 | +5.60% | +4.93% | −0.70% | 6/6 | 0.26% |
| Interleaved p99 | +3.38% | +3.51% | −0.74% | 4/6 | 0.56% |
| Batched p99 | +4.63% | +3.74% | −2.50% | 5/6 | 1.54% |

Process p99 decreased in four of six interleaved pairs and five of six batched pairs. The large p99 increase in the short concise run did not repeat here. Shorter windows were mixed. Interleaved batch p99 rose 0.57% while block p99 fell 0.29%. In the batched schedule, batch p99 fell 1.55% while block p99 rose 0.20%. The p50 improvement was more consistent. The C# gaps, absolute differences and paired changes use separate medians, so the table’s C# columns need not reproduce the paired change.

## Separately launched profiles

| Median phase gap to C# in µs | Batched before | Batched after | Interleaved before | Interleaved after |
| --- | ---: | ---: | ---: | ---: |
| SDK execution | +1.46 | +0.57 | +1.46 | +1.34 |
| Handwritten Npgsql executing the SDK command | +1.46 | +0.21 | +1.53 | +1.40 |
| SDK row reading | +1.15 | +0.85 | +1.21 | +0.79 |
| SDK result assembly and completion | +0.73 | +1.15 | +0.92 | +1.44 |

The [before](baseline/profile/summary.json) and [after](candidate/profile/summary.json) phase runs each cover 18 paired blocks per schedule. The interleaved execution gap narrowed by 0.11 µs on unrounded numbers. Interleaved read time also moved closer to C#, while the time to finish the result moved further away. Absolute interleaved execution medians rose from 68.92 to 112.40 µs for Cohesive and from 67.69 to 111.79 µs for C#. This large shift across launches limits causal interpretation. The gap is a median of within-block differences, so it can differ from subtracting the two absolute medians.

| Other measurements | Before | After |
| --- | ---: | ---: |
| Concise SDK vs C# bytes per basket | 1,901 vs 2,865 | 1,873 vs 2,848 |
| Paired allocation saving | 33.66% | 34.28% |
| Short concise p50 gap | +12.39% | +10.22% |
| Short concise p99 gap | +3.56% | +22.39% |
| Short explicit p50 gap | +3.30% | +9.87% |
| Short explicit p99 gap | +7.34% | +10.79% |
| Shared-reader batched p50 gap | +3.69% | +3.21% |
| Shared-reader interleaved p50 gap | +3.95% | +2.88% |

Both authoring APIs passed the existing nine-case regression checks. The short [baseline](baseline/concise/summary.json) and [candidate](candidate/concise/summary.json) matrices gave larger p99 gaps on the new build. The six-process shared runs ([before](baseline/shared/summary.json), [after](candidate/shared/summary.json)) include two explicit readers and one concise reader on each build. Only the matched comparison above runs both SDK builds side by side.

## What contributes to the execution gap?

The [previous profile](../execute/README.md) measured a 1.65 µs interleaved gap to conventional C# inside `ExecuteReaderAsync`. A [fresh run on the same SDK](baseline/profile/summary.json) measured 1.46 µs. Handwritten Npgsql executing the generated SQL still trailed C# by 1.53 µs. The SDK and handwritten reader differed by just −0.05 µs when executing the same SQL.

The [controls](controls/summary.json) run the handwritten Npgsql reader on the original SDK, with 1,327,104 checked baskets across nine Linux processes. The [task timer](../execute/submit.patch) splits execution at the point where Npgsql returns a task. That split includes any synchronous completion in the first interval. The remaining wait can include PostgreSQL execution, socket delivery and continuation scheduling.

| Interleaved diagnostic | Task return, µs | Remaining wait, µs | Execution, µs | Lower execution time |
| --- | ---: | ---: | ---: | ---: |
| [Generated SQL vs C#](width.patch) | +0.31 | +1.54 | +1.85 | 0/18 |
| Direct limit vs generated | −0.13 | −0.17 | −0.38 | 16/18 |
| Omit repeated ID vs generated | −0.10 | −0.22 | −0.32 | 16/18 |
| [Equal length](features.patch) · omit repeated ID | −0.12 | −0.22 | −0.44 | 15/18 |
| Equal length · omit nullable marker | −0.13 | −0.46 | −0.52 | 16/18 |
| Equal length · omit overflow limit | −0.12 | −0.17 | −0.36 | 15/18 |
| [Separate preparation](layout.patch) · equivalent copy vs generated | −0.08 | +0.01 | +0.06 | 8/18 |
| Direct limit vs equivalent copy | −0.08 | −0.04 | −0.18 | 15/18 |
| Omit ID on top of direct limit vs direct limit | +0.02 | −0.10 | −0.09 | 11/18 |
| Both changes vs equivalent copy | −0.04 | −0.23 | −0.39 | 16/18 |
| Both changes vs generated | −0.13 | −0.16 | −0.25 | 17/18 |

The largest part of the gap came after task return. The strongest individual change at equal SQL length was dropping the fourth column, the nullable join marker. That can confuse a missing child with a matched row containing nulls. Dropping the overflow limit also changes the contract. Both remain diagnostic controls. We can safely reduce the number of columns from four to three by omitting a different value, the parent ID repeated in every row.

The third experiment uses the same wrapped command with a change to the case of an unquoted alias. PostgreSQL resolves it identically. The copy, direct and narrower statements get their own warmups in rotating order. The original was already prepared by the SDK. The combined change saved 0.49 µs of total call time against the copy in 18/18 interleaved blocks. Against the original SDK command it saved 0.25 µs in execution (17/18 blocks) and 0.48 µs overall (18/18). After removing the wrapper, omitting the ID helped execution in only 11/18 blocks. Batched results were less consistent. Omitting the ID alone at equal length increased batched execution time by 0.67 µs, while the combined change saved 0.48 µs against the copy in 10/18 blocks.

All comparisons are medians of paired differences across 18 blocks per schedule. Execution is reconstructed for each call before taking medians. The controls overlap and cannot be added. Each process also collected 96 executions per prepared statement with `EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON)` after timing. In the first experiment PostgreSQL medians were 10, 15 and 10 µs on generated SQL versus 9, 14 and 9.5 µs on conventional SQL. These separate server measurements include instrumentation and omit normal client delivery. They cannot identify a precise network or scheduler share.

## What shipped

[SDK 6340387b](https://github.com/cohesivesystems/cohesive/commit/6340387b7b33778d89fcbd13352556bb567476ac) places the overflow limit directly on a compiler-produced lookup that already returns fields and markers in reader order. Rehydrated artifacts and projections that remove markers retain their explicit projection. For independent, non-streaming nested reads on UTF-8 connections the reader also checks whether a strict equality under `COLLATE "C"` fixes the leading text field to the bound parameter. A disjunction, a different parameter, ordinary column equality alone or a changed binder fails that proof. Transactions and retained sessions keep the full set of fields.

On this basket the compiled artifact remains 499 characters long. The [runtime command](candidate/profile/summary.json) drops from 668 to 481 characters. PostgreSQL returns child ID, quantity and the nullable presence marker. The reader restores the validated ID into the first logical slot and charges its UTF-8 byte count for **each row** before reading the remaining fields asynchronously. The original 65,536-byte budget, 64-row limit plus one overflow row, two parameters and pool resets remain in effect.

The [candidate probe](narrow.patch) requires the exact SQL on the single connector and uses the same physical projection in its handwritten SQL control. The schema-backed arm keeps its full projection. The phase studies check both columns of `orders_pkey` with no discarded rows. The native regression test covers a multibyte key, duplicate IDs in separate tenants, missing and empty parents, exact byte capacity, one byte short, a retained session and overflow.

## Matched comparison

Each reader uses the same .NET 10.0.13 host, Npgsql pool and PostgreSQL 17.10 fixture within a process. [The isolated client](../parameters/assemblies.patch) loads **both** the PostgreSQL adapter and its SQL renderer from the selected build. Replay verifies both hashes, the logical query, the complete SQL and the artifact for each reader. The conventional C# arm stays in the default load context.

The [12 launches](crossover/inputs.json) cover six preparation orders. Each order runs twice, swapping which revision is duplicated and alternating the first layout. Readers run all 24 permutations within each block. Each process checks 18,432 timed baskets per reader per schedule. The comparison pools calls before taking each process quantile and represents the duplicated build by the geometric mean of the two independent preparations. It then takes the geometric mean of opposite-layout ratios and reports the median over six pairs. The C# gaps and absolute differences are separate medians over 12 processes. The duplicate spread is the median larger-to-smaller ratio of identical readers minus one.

## Replay and collection
Run from the eval checkout with Python 3.13. Offline replay checks the hashes, definitions, plan evidence, prepared binaries, all timing permutations and every report. The comparison pins each adapter and SQL renderer and requires identical logical and compiled artifacts. The phase probes check each physical command separately.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k basket_wire
```

For a new collection, point `sdk` at a clone containing both commits and use Docker and .NET 10. The comparison builds its client from the shared outputs, so keep both work directories until it finishes.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
mkdir "$work/results"
for build in baseline candidate; do
    if [ "$build" = baseline ]; then
        revision=f553d5ca83049b37619d570be86ae2eb176390da
        study=basket-two-slots
        set --
    else
        revision=6340387b7b33778d89fcbd13352556bb567476ac
        study=basket-direct-limit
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
    python3.13 -B "$profile" "$sdk" --study "$study" --baseline "$base" --work "$dir/profile"
    for arm in explicit concise profile shared; do
        cp -R "$dir/$arm/results" "$work/results/$build/$arm"
    done
done
python3.13 -B "$profile" "$sdk" --study basket-wire --baseline "$work/results/baseline/explicit" --work "$work/controls"
python3.13 -B "$profile" "$work" --study basket-decoder-adapters --baseline "$work/results" --work "$work/crossover"
```
