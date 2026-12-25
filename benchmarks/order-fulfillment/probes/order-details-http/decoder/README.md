# Typed page latency after buffered string reuse

**The earlier page latency regression did not reproduce under matched load.** The revised SDK removes measurable decoder overhead and keeps allocation near 4,541 bytes per page, about 1.78× C#. Whole-request p99 remains variable.

The [socket follow-up](../socket/README.md) measures reset work, PostgreSQL execution and worker handoff inside the command interval.

## Same-process comparison of published SDKs

The separate matrix runs saw C# p50 vary from 65.6 to 148.5 µs. To reduce that confound, the [comparison client](../crossover/profile.patch) loads all three uninstrumented SDK builds in isolated assembly contexts with one Npgsql provider, connection pool and prepared statement cache. It checks the [loaded adapter hashes](crossover/inputs.json) and rotates the reader order on every page so each reader occupies every position equally often at each cursor. It warms up for eight rounds, then times 36 rounds of 512 calls per reader. All 73,728 results were checked outside the timer.

| Reader | p50 µs | p50 gap to C# | p99 µs | p99 gap to C# |
| --- | ---: | ---: | ---: | ---: |
| C# | 79.8 | — | 258.0 | — |
| Copy d5f1783e | 86.9 | +8.7% | 283.2 | +5.7% |
| Reuse 565be252 | 85.9 | +7.3% | 280.5 | +5.6% |
| Direct 08e9fe0a | 85.6 | +7.6% | 283.1 | +3.8% |

[Paired ratios](crossover/summary.json) compare each reader directly within the same rounds. Relative to copying, reuse reduced p50 by 1.3% and changed p99 by less than 0.1%. Direct reduced p50 by 1.3% (30/36 wins) and p99 by 3.1% (22/36 wins) relative to copying. Compared with reuse, direct was 0.3% slower at p50 and 1.0% faster at p99 (20/36 wins). These are measured differences in one process. They do not establish a repeatable whole-request speedup over reuse.

## Was string reuse responsible?

The [previous comparison](../strings/README.md) saw the paired page p50 gap grow from 5.0% to 7.4–7.7% and p99 from 5.6% to 7.8–10.6%. In a fresh [control](control/summary.json) on the same SDK `565be252`, those gaps were 6.3% and 3.8%. The historical difference did not reproduce consistently.

To separate column work from round-trip variability, the [instrumented client](profile.patch) rotates seven readers at each cursor on one pooled connection. The [SDK instrumentation](sdk.patch) runs only in a disposable export of `565be252`. It times the call to `ExecuteReaderAsync` through its continuation and sums field-decoding time across the page. For C# the row timer includes construction and adding the header to the list. SDK DTO construction occurs after scalar decoding. Validation occurs outside total time. The direct diagnostic requires a resident text field. The shipping path also handles streams.

Each of [three](probe1/summary.json) [independent](probe2/summary.json) [processes](probe3/summary.json) warms up for six rounds, then measures 12 rounds of 512 pages per reader. Each cycle returns 8, 3, 0 and 8 rows. All 129,024 measured calls check row count, order and fields. The table uses only eight-row pages for decode time. Each percentage is the median of paired round ratios relative to the existing reuse implementation. Wins count lower eight-row median decode times across 36 rounds.

| Variant | Change from reuse | Trial 1 | Trial 2 | Trial 3 | Wins |
| --- | --- | ---: | ---: | ---: | ---: |
| Copy | Return to the previous segmented copy | +58.3% | +46.9% | +59.2% | 0 |
| NoLength | Omit the extra wire-length lookup | −2.6% | −4.1% | −7.4% | 36 |
| OneCount | Validate and charge UTF-8 once | −2.6% | −4.2% | −5.0% | 32 |
| Both | Combine those changes | −5.3% | −7.9% | −8.3% | 36 |
| Direct | Also bypass the async scalar state machine for prepared strings | −12.3% | −16.3% | −6.1% | 34 |

The direct variant won 26 of 36 rounds on whole-page p50 and 18 of 36 on p99. Reverting to the copy lost all 36 on decode time. The median whole-page p99 ratio for copying relative to reuse was 0.977, 1.042 and 0.985 across the trials. Those results give no consistent evidence that reuse caused the earlier tail regression.

### Where slow requests spent time

These are medians across rounds for the reuse reader. Each round's tail consists of the calls at or above that round's nearest-rank p99. The last column is the median command share on those same calls. The command interval includes PostgreSQL, network delivery, Npgsql and continuation scheduling, which this experiment cannot separate.

| Trial | Total p99 µs | ExecuteReaderAsync p99 µs | p99 of time outside ExecuteReaderAsync µs | Command share on tail calls |
| --- | ---: | ---: | ---: | ---: |
| 1 | 185.0 | 178.8 | 12.0 | 96.1% |
| 2 | 100.4 | 95.2 | 7.9 | 94.8% |
| 3 | 343.2 | 331.1 | 32.1 | 96.4% |

The component percentiles are computed independently and do not add. C# spent 97.7–98.4% of tail time in the command interval. The large fluctuations in both readers were concentrated there. This does not attribute the entire SDK/C# gap to the command.

### SDK change

[08e9fe0a](https://github.com/cohesivesystems/cohesive/commit/08e9fe0aba9de0e8b63672555a35e4ed7834e620) keeps the original string returned by [Npgsql 10.0.3](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/Internal/PgReader.cs) and completes that read inline. Once positioned, a prepared reader already holds the decoded string. The adapter removes a redundant call to `GetBytes` and uses the new `SqlUtf8.GetTextByteCount` to validate and charge decoded text with one UTF-8 count. The provider exposes unbuffered text as a `StreamReader`, which retains incremental, cancellable reads. The [tests](https://github.com/cohesivesystems/cohesive/blob/08e9fe0aba9de0e8b63672555a35e4ed7834e620/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) cover multi-buffer values, wire encodings, cumulative limits and reader disposal after rejection.

## Native matrix

The [unmodified matrix](../matrix/README.md) ran against PostgreSQL 17.10 on Linux in the Docker VM using one client and ordinary pooling. The [control](control/summary.json), [candidate](native/summary.json) and [repeat](repeat/summary.json) comprise nine fresh trials, 248,832 checked operations and 27,648 page calls. Each collection has 36 paired rounds, with 128 calls per reader per case after six warmup rounds per trial. Absolute values are medians of batch metrics. Gaps use within-round ratios.

| Run | C# / SDK B per page | Paired bytes | C# / SDK p50 µs | Paired p50 gap | C# / SDK p99 µs | Paired p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Control 565be252 | 2563.7 / 4545.9 | 1.773× | 65.6 / 69.4 | +6.3% | 91.6 / 96.5 | +3.8% |
| New 08e9fe0a | 2553.6 / 4541.6 | 1.779× | 148.5 / 157.8 | +12.0% | 321.3 / 322.2 | +9.2% |
| Repeat 08e9fe0a | 2554.3 / 4541.1 | 1.778× | 85.1 / 93.4 | +5.0% | 205.3 / 229.3 | +8.3% |

The standalone p50 gap widened in one collection and narrowed in the repeat. The p99 gap widened in both relative to the fresh control. The control itself crossed the [previous](../strings/native/summary.json) sibling p50 threshold of 1.532× with trial ratios 1.689, 1.559 and 1.610. Both new collections passed [all nine checks](../matrix/README.md#regression-checks) against both baselines. All trials are included.

The [final EventPipe profile](after/summary.json) separately checked 16,384 pages per reader. The [SDK sample sites](after/sdk.json) contain 39 string allocation ticks in Npgsql text reader creation and zero in the bounded copy. Sampled traffic agreed with each process counter within 0.6%. The uninstrumented matrix determines the saving. The [copying baseline](../strings/control/summary.json) allocated 4,845 bytes per page.

## Reproduce

Verify all raw data and summaries offline from the eval root.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/decoder"
python3.13 -B "$probe/order/test_prepared.py" -k decoder
python3.13 -B "$probe/profile_allocations.py" "$study/crossover" --study crossover --baseline "$study/native"
for run in probe1 probe2 probe3; do
  python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study decoder --baseline "$study/control"
done
python3.13 -B "$probe/profile_allocations.py" "$study/after" --study materialization --baseline "$study/native"
for run in control native repeat; do
  python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study matrix
done
```

For a fresh collection, use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing all three SDK commits. The decoder diagnostic applies [two](profile.patch) [patches](sdk.patch) to disposable copies and records both hashes. The native measurements do not use either patch. To check regressions add `--baseline "$study/control"` or `--baseline "$probe/strings/native"` to a matrix replay.

```sh
work=$(mktemp -d)
old=565be2522cd24995009c639c678e6a5bc50bd26f
new=08e9fe0aba9de0e8b63672555a35e4ed7834e620
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$old" --work "$work/control"
for run in probe1 probe2 probe3; do
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study decoder --baseline "$work/control/results" --work "$work/$run"
done
for run in native repeat; do
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$new" --work "$work/$run"
done
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study crossover --baseline "$work/native/results" --work "$work/crossover"
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study materialization --baseline "$work/native/results" --work "$work/after"
```
