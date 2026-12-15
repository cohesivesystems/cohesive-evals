# Pooled page decoding with connection resets

**The final reader was 3.1% behind hand-written C# at p99 and 3.3% behind at p50.** In six interleaved trials, p99 fell 1.46% and p50 fell 1.65% against the prior PR tip. The p99 effect varied between the two groups of trials. The [native matrix](native/summary.json) still measured 31.0% fewer bytes per page than C# with normal pool resets.

## Where the earlier 4.3% gap came from

The [previous interleaved study](../pool-read/README.md) found a 4.3% p99 gap to C# on [6691cf69](https://github.com/cohesivesystems/cohesive/commit/6691cf695cf2dac666708d56cc7e773753c90697). We kept ordinary Npgsql connection resets enabled throughout this follow-up. All measurements use one serial Linux caller in the Docker VM, PostgreSQL 17.10, .NET 10.0.13 and Npgsql 10.0.3. They cover typed page reads only.

The [diagnostic](profile.patch) captures the actual SQL and checks the values of the tenant and cursor parameters. It rotates four readers on the same one-connection pool, with auto-prepare enabled. Both SQL replays reuse a data-source command with two parameters. Npgsql still returns the connection after each call.

| Reader | Query | Row handling |
| --- | --- | --- |
| sdk | Generated | Compiled projection with an eight-row limit and 65,536-byte budget |
| generated | Identical generated SQL | Hand-written C# with typed getters |
| flat | Single SELECT with the same two parameters, collation and sort | Same getters and command lifecycle as generated |
| csharp | Original fixture query with a literal tenant and bound cursor | Original C# baseline with a fresh command |

The [baseline profile](before/summary.json) reproduces a 4.0% p99 gap. Both generated and flat SQL used the unique number index without a sort. Replaying the two SQL shapes with the same C# reader showed a 1.44 µs median difference in whole-page p99. Its sign changed between trials. With the SQL held constant, the SDK took 5.25 µs longer at whole-page p99 than the generated replay. This comparison includes binding, sequential access, result checks, projection and cleanup.

| Paired p99 difference, µs | Trial 1 | Trial 2 | Trial 3 | All rounds |
| --- | ---: | ---: | ---: | ---: |
| Generated replay minus flat replay, whole page | −4.94 | +2.04 | +5.19 | +1.44 |
| SDK minus generated replay, after ExecuteReaderAsync | +4.44 | +3.98 | +4.04 | +4.21 |
| SDK minus original C#, after ExecuteReaderAsync | +4.56 | +4.19 | +4.06 | +4.29 |

**The largest consistent local difference was finishing the page.** Against the original C# reader the paired p99 differences were 0.29 µs in setup, 3.65 µs awaiting the reader and 4.29 µs after it returned. These are separate distributions. They cannot be added to reconstruct p99.

The [markers](sdk.patch) also let us follow the same slow calls across all stages. Selecting calls at or above each round’s whole-page p99 gave 648 calls per arm. SDK and C# averaged 304.9 and 306.8 µs respectively inside execution, compared with 13.34 and 6.80 µs afterward. Execution accounts for most of the wait for both. The finish interval includes reading, decoding, constructing the result and releasing provider resources. The [earlier field measurements](../row-loop/README.md) identified text and integer acquisition as expensive parts of this loop.

## Decoder experiment

[dd59f525](https://github.com/cohesivesystems/cohesive/commit/dd59f5259f1fa564433e51cb29ddb581f3844271) selects the wire decoder for each ordinal on its first non-null value. The exclusive array workspace clears these selections before reuse. Text still requires a matching type and UTF-8 encoding. Exact int4 and int8 now share the short-field stream path, with signed big-endian decoding. A completed read can finish inline. A pending or short read is awaited to completion with cancellation. Other physical widths use Npgsql conversions.

The reader still charges the cumulative budget before copying a short payload. A 7-byte budget rejects an 8-byte integer without changing the scratch buffer. The [native tests](https://github.com/cohesivesystems/cohesive/blob/dd59f5259f1fa564433e51cb29ddb581f3844271/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) cover both signed 64-bit boundaries, a null first row, int4 to int8 conversion, byte limits, cancellation and adjacent fields.

**The decoder-only result was mixed.** Its [first crossover](decoder/crossover/summary.json) lowered p50 by 0.5% against 6691cf69 but worsened p99 by 3.3%, winning only 44 of 108 p99 comparisons. The [instrumented run](decoder/after/summary.json) shows a smaller relative finish p99 (2.01× C# vs 2.46× before), with absolute times higher on all four arms. The [matrix](decoder/native/summary.json) had the SDK 0.4% ahead of C# at p99 and the [matched comparison](decoder/sessions/sessions.json) had it 5.6% behind. These measurements are retained separately.

## Removing a redundant page projection

Both the original and decoder-only prepared plans showed a Subquery Scan above Limit above Index Scan. The page carried the sort key twice. The final SELECT dropped the hidden copy and repeated the same order. The flat control had only Limit and Index Scan.

[14984d9d](https://github.com/cohesivesystems/cohesive/commit/14984d9d6c4ebc40487fbf8b565749ed23e87e19) lets the SQL builder fold this final column projection into the page. Every outer ordering term must resolve through a qualified column alias to the same inner expression with identical direction and null placement. The page keeps its own ordering, limit, offset and predicates. A second limit, a computed projection or a different sort prevents the fold. [Tests](https://github.com/cohesivesystems/cohesive/blob/14984d9d6c4ebc40487fbf8b565749ed23e87e19/src/Cohesive.Tests/Postgres/PostgresSqlConstructionTests.cs) cover multi-key order, aliases, null placement and nested limits.

The [first plan check](terminal/after/summary.json) found Limit above Subquery Scan above Index Scan. This removed a SQL layer but only moved the extra plan node. The [first interleaved comparison](terminal/crossover/summary.json) favored this revision by 1.0% at p50 and 0.7% at p99 against 6691cf69, winning 56 of 108 p99 rounds. Its [matrix](terminal/native/summary.json) and [matched runs](terminal/sessions/sessions.json) are saved separately.

[26569643](https://github.com/cohesivesystems/cohesive/commit/26569643c7ae2c3018256cd8ebea7fe6095f5eb4) applies the same equivalence check to a page whose input is already ordered. Exactly one side may set the page boundary. The [final prepared plans](after/summary.json) show Limit directly over Index Scan with no explicit sort, matching the flat control. The estimated plan width fell from 18 to 14 bytes. SQL text went from 1,780 to 1,417 to 1,057 characters. The plan widths are PostgreSQL estimates, separate from managed allocations and network bytes.

The final diagnostic still showed elevated finish cost. Its p99 was 2.40× C# (21.52 vs 8.60 µs by median round p99), compared with a 2.46× paired ratio on the earlier SDK. The whole-page p99 gap was 4.1% under instrumentation. Both readers ran slower than in the first profile. The extra plan node is gone, but this diagnostic does not establish that the changes consistently reduced post-execution latency. The following comparison measures the combined effect without markers.

## Interleaved confirmation

The [uninstrumented crossover](crossover/summary.json) rotates the original command reuse revision (`pooled`, 6691cf69), the first projection fold (`terminal`, 14984d9d), the final SDK (`direct`, 26569643) and C#. The [client](../crossover/profile.patch) uses the same Npgsql pool and plan cache for all four readers. Each call still releases its connection to the pool with resets enabled. Six separate processes ran as two groups of three, giving 216 rounds and 442,368 checked pages. Each comparison uses the median ratio within paired rounds. The groups are reported separately because the initial decoder measurements were noisy.

| Within-round change | Initial 108 | Repeat 108 | All 216 | Final faster |
| --- | ---: | ---: | ---: | ---: |
| p50 vs 6691cf69 | −1.40% | −1.81% | −1.65% | 175 |
| p99 vs 6691cf69 | +0.53% | −4.40% | −1.46% | 124 |
| p50 vs 14984d9d | −0.50% | −0.53% | −0.50% | 135 |
| p99 vs 14984d9d | +1.30% | −2.48% | −0.88% | 114 |
| p50 vs C# | +3.24% | +3.42% | +3.32% | 6 |
| p99 vs C# | +3.31% | +1.92% | +3.07% | 89 |

The original 6691cf69 reader ran 5.31% behind C# at p99 in these six trials, compared with 4.27% in the earlier study. Use the within-round comparisons to estimate the change. Medians against different controls need not compose. The p50 improvement repeated. Most of the p99 improvement came from the last two processes. The data support a small aggregate improvement with substantial run-to-run variation.

## Separate native runs

All nine [native matrix operations](native/summary.json) passed the regression checks against [6691cf69](../pool-read/native/summary.json). The separate [matched comparison](sessions/sessions.json) rotates pooled and retained calls for both readers. Positive latency values mean the SDK took longer. Each row compares the same connection policy on both sides.

| Final SDK vs hand-written C# | p50 | p99 | SDK B/page | C# B/page |
| --- | ---: | ---: | ---: | ---: |
| Matrix, pooled | +1.6% | −12.0% | 1,763 | 2,553 |
| Matched, pooled | +1.9% | +5.3% | 1,761 | 2,552 |
| Matched, retained | +3.5% | +6.3% | 1,373 | 1,364 |

The matrix uses 128 pages per reader per round, making the second slowest observation its p99. The matched run and crossover use 512. The matrix and matched studies run each SDK revision in a different process. The interleaved comparison is the stronger test of this change. The prior PR tip allocated 1,763 B/page in the matrix, so its allocation savings held.


## Reproduction

From the eval checkout root, set `sdk` to a Cohesive checkout containing all published commits used below, plus e2febcd5. Collection uses Python 3.13, Docker and .NET 10. Each diagnostic and intermediate crossover uses three independent clients and databases. The final crossover uses six. Per trial, eight warmup rounds precede 36 rounds of 512 measured pages per reader. Each cursor (512, 1021, 1024, 0) sees each reader in every position equally. Each group of three trials checks 221,184 measured pages. The matrix and four-way sessions use the [established schedules](../pool-read/README.md).

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
study="$probe/page-cost"
prior="$probe/pool-read/native"
run_page_study() {
    python3.13 -B "$probe/profile_allocations.py" "$@"
}

# Replay the saved data offline.
run_page_study "$study/native" --study matrix --baseline "$prior"
run_page_study "$study/before" --study page-cost --baseline "$prior"
run_page_study "$study/after" --study page-cost --baseline "$study/native"
run_page_study "$study/crossover" --study fold-cross --baseline "$study/native"
run_page_study "$study/terminal/crossover" --study page-cross --baseline "$study/terminal/native"
run_page_study "$study/decoder/crossover" --study decode-cross --baseline "$study/decoder/native"
python3.13 -B "$probe/order/test_prepared.py" -k page_cost -k fold_confirmation

# Collect one fresh series without editing either SDK checkout.
work=$(mktemp -d)
run_page_study "$sdk" --study page-cost --baseline "$prior" --work "$work/before"
for rev in dd59f5259f1fa564433e51cb29ddb581f3844271 14984d9d6c4ebc40487fbf8b565749ed23e87e19 26569643c7ae2c3018256cd8ebea7fe6095f5eb4
do
    target="$work/$rev"
    run_page_study "$sdk" --study matrix --baseline "$prior" --work "$target" --revision "$rev"
    base="$target/results"
    case "$rev" in
        dd59f525*) cross=decode-cross ;;
        14984d9d*) cross=page-cross ;;
        *) cross=fold-cross ;;
    esac
    run_page_study "$sdk" --study "$cross" --baseline "$base" --work "$target/crossover"
    run_page_study "$sdk" --study page-cost --baseline "$base" --work "$target/after"
    for trial in first second third
    do
        run_page_study "$sdk" --study page-session --baseline "$base" --work "$target/$trial"
    done
done
```
