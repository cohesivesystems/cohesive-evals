# PostgreSQL execution for bounded basket lookups

**Interleaved p50 improved 0.69% (0.52 µs) and batched p50 improved 0.33% (0.21 µs).** The new build won all six reversed pairs in each schedule. The concise reader retained a 33.6% allocation advantage over conventional C#.

The [matched comparison](crossover/summary.json) covers 1,769,472 checked calls in 12 fresh processes. It compares the [previous decoder](../decoder/README.md) with [Cohesive #868](https://github.com/cohesivesystems/cohesive/pull/868) after folding the joins and computing the nullable marker directly. The SQL changed while the logical query stayed fixed.

| Schedule and metric | Before vs C# | After vs C# | Paired change | New build faster | Identical-reader spread |
| --- | ---: | ---: | ---: | ---: | ---: |
| Interleaved p50 | +6.68% | +5.94% | −0.69% | 6/6 | 0.28% |
| Batched p50 | +5.06% | +4.98% | −0.33% | 6/6 | 0.29% |
| Interleaved p99 | +4.30% | +4.62% | +0.45% | 2/6 | 2.20% |
| Batched p99 | +2.94% | +3.08% | +0.66% | 2/6 | 3.71% |

Interleaved p50 improved by 0.55–0.98% across pairs. Batched improvements ranged from 0.09% to 0.53%, closer to the variation between duplicate readers. The C# gaps, paired ratios and absolute changes are separate medians.

Process p99 rose slightly in both schedules, with four of six pairs slower in each. These shifts are smaller than the typical spread between identical readers. Shorter windows give mixed results. Median batch p99 fell 0.19% interleaved and 0.53% batched, while block p99 moved +0.54% and −0.15% respectively. The runs support a small p50 improvement and leave the tail effect uncertain.

## Execution profile on both builds

The [baseline](baseline/profile/summary.json) and [candidate](candidate/profile/summary.json) phase studies each use three processes with 18 paired blocks per schedule. The split timer is confined to the diagnostic controls below. These measurements use the standard SDK phase clocks.

| Median difference in µs | Batched before | Batched after | Interleaved before | Interleaved after |
| --- | ---: | ---: | ---: | ---: |
| SDK vs C# in `ExecuteReaderAsync` | +1.32 | +1.53 | +2.10 | +1.65 |
| Handwritten Npgsql on SDK SQL vs C# in execution | +0.01 | +0.65 | +2.69 | +1.54 |
| SDK vs C# reading rows | +1.08 | +1.08 | +1.21 | +1.17 |
| SDK vs C# finishing the result | +0.54 | +0.60 | +0.77 | +0.86 |

The interleaved execution gap narrowed by 0.46 µs on fresh runs. Batched execution moved the other way by 0.21 µs. Absolute interleaved SDK execution medians rose from 64.60 to 65.64 µs and C# rose from 62.85 to 63.94 µs across launches. Each gap is a median of paired within-block differences, so it need not equal the difference of absolute medians. The 2.60 µs observation that prompted the study came from an earlier launch. Subtracting the new figure from it would overstate the evidence for a gain.

## Which part of execution changed?

The [previous study](../decoder/README.md) measured a 2.60 µs interleaved gap to conventional C# inside `ExecuteReaderAsync`. In a [fresh baseline](baseline/profile/summary.json) on [b48fbe7c](https://github.com/cohesivesystems/cohesive/commit/b48fbe7c64e8714f5f866e62f18c86d2b311b9f3) the gap was 2.10 µs. The handwritten Npgsql reader running the SDK statement still trailed C# by 2.69 µs. The basket uses eight children and a single pooled connector with auto-prepare and connection resets enabled.

The [execution controls](controls/summary.json) change only the command and its arguments on the handwritten reader. They check 1,327,104 timed calls across nine Linux launches. Every arm checks the parent and eight sorted children. The diagnostic reader consumes the same three data columns throughout. When present, PostgreSQL also sends the fourth column, the marker. The SDK reads it in the separate native comparison.

The [split timer](submit.patch) measures work up to the return of the Npgsql task and the interval from there through completion. The first interval can include synchronous completion. The second includes any remaining PostgreSQL work, socket delivery and continuation scheduling. We sum both intervals **per request** before computing execution medians. A completed task can have zero measured wait. Each entry below is a median of within-block differences in µs over 18 interleaved blocks, with lower execution time counted as a win.

| Interleaved control | Task return | Remaining wait | Execution | Wins |
| --- | ---: | ---: | ---: | ---: |
| Generated SQL vs C# | +0.50 | +1.84 | +2.40 | 0/18 |
| Compact SQL vs generated | −0.33 | −0.46 | −0.76 | 18/18 |
| Compact vs same query padded to generated length | −0.25 | −0.20 | −0.44 | 16/18 |
| Padded vs generated | −0.13 | −0.25 | −0.38 | 16/18 |
| [Remove the row limit](shape.patch) vs compact | −0.04 | −0.18 | −0.33 | 12/18 |
| Remove ordinal comparisons vs compact | −0.04 | −0.25 | −0.41 | 18/18 |
| Remove marker and its derived table vs compact | −0.04 | −0.65 | −0.78 | 16/18 |
| [Repeat marker removal](witness.patch) vs compact | −0.02 | −0.73 | −0.69 | 18/18 |
| Use join equality as marker vs compact | 0.00 | −0.22 | −0.08 | 13/18 |
| Use conditional marker vs compact | −0.04 | −0.19 | −0.20 | 13/18 |

The largest part of the observed gap came after task return. Eliminating the outer-join marker and its subquery produced the largest individual reduction in the equal-length controls. The repeat confirmed the direction. Most of that saving depends on removing the column entirely, which would lose information for mappings without a proven non-null payload. Keeping the marker and compacting the SQL also helped. These controls overlap and cannot be summed.

After timing, each process located its own prepared statements by exact SQL with a generic plan and replayed each 96 times under `EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON)`. All returned eight rows. PostgreSQL execution medians for generated SQL versus C# were 12 vs 10, 11 vs 10 and 9 vs 8.5 µs. There is measurable server work in the gap, but these separate executor measurements have microsecond resolution, include instrumentation and omit normal client delivery. They cannot apportion the remaining wait between the database, socket and scheduler.

One [rejected control](rejected/rejected.patch) accidentally removed the tenant predicate. The second tenant in the fixture produced [duplicate children](rejected/failure.json) and stopped collection. No timings from that attempt enter the report. The corrected control retains both keys, and replay rejects a missing tenant.

## Compiler change and safeguards

[SDK f553d5ca](https://github.com/cohesivesystems/cohesive/commit/f553d5ca83049b37619d570be86ae2eb176390da) folds column-only projections and removes the derived table used for the nullable side of plain joins. A strict equality such as `orders.id = lines.order_id` proves that a matching row has a non-null right key. A missing child nulls that key on the outer join. The compiler can therefore emit the same nullable Boolean marker directly.

```sql
CASE WHEN "lines"."order_id" IS NOT NULL THEN TRUE END
```

This preserves a real match even when all projected child data are null. Filtered right inputs, colliding aliases and joins without the required proof retain the original query. A PostgreSQL test runs the original and folded forms on a null payload, an unmatched parent and a null foreign key. The compiler keeps all output aliases, ordinal comparisons, index predicates and two parameters. Every SDK setup plan in the profiles and controls uses both `tenant` and `id` in `orders_pkey` and discards zero rows.

The compiled statement shrank from 1,165 characters to 499. With the unchanged bounding projection, it went from 1,334 to 668. The maximum remains 64 rows plus an overflow sentinel, and the 65,536-byte limit still applies to all data and marker fields. The change leaves asynchronous reads and connection reset behavior intact. Recompiling can change SQL and artifact fingerprints.

## Other native runs

| Basket measurement | [Before](baseline/concise/summary.json) | [After](candidate/concise/summary.json) |
| --- | ---: | ---: |
| Concise SDK vs C# bytes per basket | 1,927 vs 2,893 | 1,900 vs 2,866 |
| Paired allocation saving | 33.28% | 33.62% |
| Short concise matrix p50 gap | +18.27% | +14.38% |
| Short explicit matrix p50 gap | +14.28% | +0.75% |
| Shared-reader batched p50 gap | +4.19% | +5.06% |
| Shared-reader interleaved p50 gap | +7.30% | +4.94% |

The [baseline](baseline/shared/summary.json) and [candidate](candidate/shared/summary.json) shared-reader runs each put the concise reader beside two explicit readers on one build. The ratios to C# vary considerably by launch. The two SDK builds share a process only in the direct comparison above. Both authoring APIs passed the nine-case regression checks.

## Matched comparison

Each reader uses the same .NET 10.0.13 host, Npgsql pool and PostgreSQL 17.10 fixture within a process. [The isolated client](../parameters/assemblies.patch) loads **both** the PostgreSQL adapter and its SQL renderer from the selected build. Replay verifies both hashes, the logical query, the complete SQL and the artifact for each reader. The conventional C# arm stays in the default load context.

The [12 launches](crossover/inputs.json) cover six preparation orders. Each order runs twice, swapping which revision is duplicated and alternating the first layout. Readers run all 24 permutations within each block. Each process checks 18,432 timed baskets per reader per schedule. The comparison pools calls before taking each process quantile and represents the duplicated build by the geometric mean of the two independent preparations. It then takes the geometric mean of opposite-layout ratios and reports the median over six pairs. The C# gaps and absolute differences are separate medians over 12 processes. The duplicate spread is the median larger-to-smaller ratio of identical readers minus one.

## Replay and collection
Run from the eval checkout with Python 3.13. Offline replay checks the hashes, definitions, plan evidence, prepared binaries, all timing permutations and every report. The comparison requires a changed statement, the same logical query and each reader’s own SQL renderer.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k basket_execute
```

For a new collection, point `sdk` at a clone containing both commits and use Docker and .NET 10. The comparison builds its client from the shared outputs, so keep both work directories until it finishes.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
mkdir "$work/results"
for build in baseline candidate; do
    if [ "$build" = baseline ]; then
        revision=b48fbe7c64e8714f5f866e62f18c86d2b311b9f3
        set --
    else
        revision=f553d5ca83049b37619d570be86ae2eb176390da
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
python3.13 -B "$profile" "$sdk" --study basket-execute --baseline "$work/results/baseline/explicit" --work "$work/controls"
python3.13 -B "$profile" "$work" --study basket-parameters --baseline "$work/results" --work "$work/crossover"
```
