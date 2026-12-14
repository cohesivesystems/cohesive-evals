# Scalar decoding and provider row buffers

**Opening the text reader after the asynchronous column check saved about 684 bytes per page.** The [previous run](../materialization/README.md) measured 2.17× the allocation of hand-written Npgsql. The fresh control measured 2.16×. The new runs measured 1.896× and 1.895×. That removes 12.4% of SDK allocation and about 23% of the excess over C#.

The [buffered string follow-up](../strings/README.md) tests the 304-byte copy identified here.

## Separating decoder costs from buffer costs

The [earlier SDK trace](../materialization/after/sdk.json) pointed to `Task<TextReader>`. To distinguish its cost from required strings and row buffers, the [probe](profile.patch) runs two versions of a sequential Npgsql read on a disposable copy of the matrix. Each fetches the same fields, awaits the same null check, reads the text asynchronously into a reusable character buffer, builds immutable rows and checks every value. Only the call that opens the reader changes.

Each batch cycles through cursors 512, 1021, 1024 and 0, returning 8, 3, 0 and 8 rows respectively. After four warmup rounds, 12 rounds alternate which arm runs first, with 128 pages per arm per round. That yields 3,072 checked pages, averaging 4.75 rows and 9.5 text fields per page. The [counter archive](probe/summary.json) records medians in bytes per page.

| Synchronous allocation window | GetTextReaderAsync | GetTextReader |
| --- | ---: | ---: |
| Open text readers | 988 | 304 |
| Copy text into final strings | 304 | 304 |
| Start integer reads | 198 | 198 |
| Box integers | 114 | 114 |
| Allocate row arrays | 228 | 228 |
| Build and freeze the row collection | 176 | 176 |

The difference at open was **72 bytes per text field**, larger in aggregate than the 404 bytes for the row arrays and collection combined. All 14,592 task-returning calls had completed when checked on these short values. The thread-local counters bracket synchronous work only and never span an await. Separate process counters include command creation, validation and other costs specific to this diagnostic. They fell in all 12 rounds. The unmodified matrix below measures the actual SDK and C# paths.

## SDK change

[SDK d5f1783e](https://github.com/cohesivesystems/cohesive/commit/d5f1783e0b215b7223118178a38bef31f9efd793) keeps the asynchronous `IsDBNullAsync` check that positions the sequential reader at the requested column. For a non-null bounded text field it then opens the reader directly on that same ordinal. With [Npgsql 10.0.3](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/NpgsqlDataReader.cs), the [text converter](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/Internal/Converters/Primitive/TextConverters.cs) can use buffered data or a column stream. Payload reads remain asynchronous and cancellable. The UTF-8 limit still applies incrementally. The [native test](https://github.com/cohesivesystems/cohesive/blob/d5f1783e0b215b7223118178a38bef31f9efd793/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) covers nulls, empty text, a large Unicode field spanning buffers, exact and insufficient budgets and reuse of the connection pool after rejection.

## Native comparison

The three [matrix](../matrix/README.md) collections cover 248,832 checked operations across nine cases, including 27,648 page calls. Each uses three separate trials on Linux in the Docker VM with PostgreSQL 17.10 and one client. Each trial warms up for six rounds, then measures 12 alternating paired rounds of 128 calls per reader per case. Values below are medians across 36 batches. Each gap is the median of within-round SDK/C# ratios, so dividing the absolute medians may give a different number.

| Run | C# / SDK B per page | Paired bytes | C# / SDK p50 µs | Paired p50 gap | C# / SDK p99 µs | Paired p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Control 751c4ebf](control/summary.json) | 2,564 / 5,534 | 2.159× | 67.0 / 72.4 | +7.3% | 93.8 / 100.9 | +9.1% |
| [New d5f1783e](native/summary.json) | 2,558 / 4,847 | 1.896× | 69.4 / 72.5 | +6.0% | 111.1 / 109.7 | +6.9% |
| [Repeat d5f1783e](repeat/summary.json) | 2,559 / 4,847 | 1.895× | 70.2 / 76.6 | +7.9% | 124.7 / 133.8 | +15.2% |

SDK traffic fell by 687 bytes per page in both runs, within 3 bytes of the probe estimate. Sibling reads fell from 19,915 to 14,731 bytes and nested reads from 36,817 to 27,603. **There was no consistent latency win.** Absolute page p99 increased for both readers. The repeat had a wider paired p99 gap than the control.

Both new runs passed the [regression checks](../matrix/README.md#regression-checks) against the fresh control and [previous archive](../materialization/native/summary.json). The unchanged control exceeded the historical basket p99 threshold of 1.253× in all three trials (1.397×, 1.312× and 1.432×). Two of three trials in each new run also crossed this threshold. All runs are included.

## Trace check

The [previous](../materialization/after/summary.json) and [new](after/summary.json) EventPipe captures each cover 16,384 checked pages per reader in separate processes. The SDK samples for `Task<TextReader>` fell from 97 to zero. The total weight attributed to scalar reads fell from 1,496 to 891 bytes per page. Total tick weight in the new capture was within 0.6% of process allocation for both readers. Sampling gives an estimate and the profiler adds overhead, so the native runs above determine the saving.

There is still about 2.29 KB of extra traffic per page. The [SDK trace](after/sdk.json) still shows strings at both Npgsql reader creation and the bounded copy, parameter objects and row arrays. Some of these costs are shared with [C#](after/csharp.json). Removing the copy would require preserving the byte limit even for values larger than the provider buffer.

## Replay and collection

From the eval repository root, verify the inputs, raw trials and summaries offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/scalars"
python3.13 -B "$probe/order/test_prepared.py" -k scalar
python3.13 -B "$probe/profile_allocations.py" "$study/probe" --study scalars --baseline "$study/control"
python3.13 -B "$probe/profile_allocations.py" "$study/after" --study materialization --baseline "$study/native"
python3.13 -B "$probe/profile_allocations.py" "$study/control" --study matrix
for run in native repeat; do
  for baseline in "$study/control" "$probe/materialization/native"; do
    python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study matrix --baseline "$baseline"
  done
done
```

For fresh collections, use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both commits. Each diagnostic exports its SDK from the indicated run. Keep the working directory outside both repositories.

```sh
work=$(mktemp -d)
old=751c4ebf7b079739d76e109836cc723edfee53ea
new=d5f1783e0b215b7223118178a38bef31f9efd793
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$old" --work "$work/control"
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study scalars --baseline "$work/control/results" --work "$work/probe"
for run in native repeat; do
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$new" --work "$work/$run" --baseline "$work/control/results"
done
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study materialization --baseline "$work/native/results" --work "$work/after"
```
