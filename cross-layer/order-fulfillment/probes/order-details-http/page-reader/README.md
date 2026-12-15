# StreamReader allocation in bounded PostgreSQL pages

**Creating a StreamReader cost a median of 3,280 B per streamed field** in each measured size and encoding above 8 KiB on [merged SDK fda77784](https://github.com/cohesivesystems/cohesive/commit/fda7778420346d45f5b7f49b1a2f06acfeed7d5f). That cost exceeds the net difference against hand-written C# on these one-row pages. Other differences between the readers offset some of it. The measurement identifies a candidate for optimization. Removing this allocation may incur other costs.

The [prior size sweep](../page-sizes/README.md) showed a discontinuity at 8 KiB. For this follow-up we kept that fixture and instrumented the synchronous constructor in a temporary SDK export. All three [native diagnostic trials](allocation/summary.json) checked one row per call, including tenant, number and the exact string. Through 8,192 bytes there were no constructions. Above 8,192 bytes, each of the 27,648 measured SDK calls constructed one reader.

| ID size in UTF-8 bytes | Constructor B/page | SDK minus C# B/page, ASCII | SDK minus C# B/page, multibyte |
| ---: | ---: | ---: | ---: |
| 8,192 | 0 | −1,055 | −972 |
| 8,193 | 3,280 | +2,291 | +2,170 |
| 16,384 | 3,280 | +2,096 | +2,160 |
| 65,527 | 3,280 | +2,569 | +2,336 |

The [SDK patch](sdk.patch) samples the current thread's allocated-byte counter immediately before and after synchronous construction. No await occurs inside this interval. The [client patch](profile.patch) takes the totals from the isolated SDK after each block. The table reports the median constructor delta per field across blocks. Of 216 streamed blocks, 215 measured exactly 3,280 bytes per field and one averaged 3,287. Whole-page allocation uses process-wide deltas around 128 calls to account for continuations and can include unrelated allocations. The reported differences are medians of within-round block differences per page. The instrumented runs do not estimate latency improvements.

The [original workload](native/summary.json) passed the nine matrix checks on the unmodified merged SDK. Short pages allocated 1,637 B/page against 2,554 for hand-written C#, a 36.0% paired reduction. The profiler does not change reader limits, SQL or normal Npgsql resets.

## Reproduction

One serial Linux client in Docker on macOS, PostgreSQL 17.10, Npgsql 10.0.3 and .NET 10.0.13. Three independent trials, each with three warmup rounds and 12 timed rounds per case. Each of two readers makes 128 calls per round for eight widths and two alphabets. Reader order alternates and both readers share a single-connector pool. This gives 147,456 checked timed pages. Cursor 1,023 returns one order. The largest ID fills the 65,536-byte budget with the five-byte tenant and four-byte number. Repetitive strings can compress in storage.

Replay with Python 3.13 from the eval root. To collect, set `sdk` to a Cohesive checkout containing the merge commit and provide .NET 10 and Docker.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k page_reader

work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --revision fda7778420346d45f5b7f49b1a2f06acfeed7d5f --baseline "$probe/page-sizes/native" --work "$work/native"
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study page-reader \
    --baseline "$work/native/results" --work "$work/allocation"
```
