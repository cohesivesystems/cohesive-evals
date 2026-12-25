# Distinct text after adjacent reuse

The [previous study](../page-fields/README.md) saved allocations when tenants repeated. This follow-up checks the cost when neither text column repeats and times the distinct order ID in the original workload. All SDK calls use the bounded Task-based page reader with normal Npgsql connection resets. The [merged SDK](https://github.com/cohesivesystems/cohesive/commit/dadc2ea6948838280efb9b50ecfe5a71818d8699) is the only production revision under test against the prior controls. No production code changed during this study.

## All-distinct control

The [fixture](distinct.patch) gives each of 1,024 orders a different five-character tenant and excludes the sentinel tenant. This changes the filter from equality to inequality. It keeps the number of columns, returned rows, text widths and cursor schedule. Compare readers **within** this workload. Differences from the original workload also include the filter change. This fixture exercises page decoding only.

The three isolated adapters are `direct` (merged SDK `dadc2ea6`), `pooled` (pre-reuse `36bad54a`) and `folded` (historical `26569643`). They share Npgsql, a single-connector pool and the same client with hand-written C#. All readers must return exactly the expected ID, tenant and number in order.

| Merged vs pre-reuse | Paired p50 | Paired p99 | p99 wins |
| --- | ---: | ---: | ---: |
| [Row loop](loops/summary.json) | 0.00% | −0.94% | 57/108 |
| [Whole page, first three trials](crossover/summary.json) | −0.11% | −0.01% | 54/108 |
| Whole page, next three trials | −0.42% | +0.31% | 51/108 |
| Whole page, all six trials | −0.26% | +0.25% | 105/216 |

Row-loop p99 changed by −0.36%, −2.89% and +0.82% across the three trials. The measured effect is small and changes direction. Whole-page p99 against the previous SDK ranged from −2.95% to +5.60% by trial. There is no clear evidence of a systematic slowdown when comparisons miss. This does not establish equivalence. The merged reader measured +3.62% at p50 and +3.14% at p99 against hand-written C# on the all-distinct workload.

## Where distinct ID time went

The [instrumented reader](sdk.patch) and [client](profile.patch) use the original page with a constant tenant. Only the first field (order ID) has detailed markers. The SDK uses the same SQL as the typed getter replay. C# uses one getter timer. The SDK has multiple timestamps, so the two instrumented durations have different overhead. These intervals compare where SDK time is spent. They cannot establish how much a different API would save.

| [SDK ns per ID](stages/summary.json) | First | Second | Third | All rounds |
| --- | ---: | ---: | ---: | ---: |
| Position at the non-null field | 32 | 36 | 27 | 32 |
| Select decoder, check length, charge budget and find prior value | 81 | 122 | 59 | 81 |
| Open, check, read and dispose column stream | 279 | 321 | 172 | 256 |
| Compare, decode and store cell | 109 | 116 | 82 | 103 |

The column stream was the largest interval in every trial. None of the 262,656 measured ID reads suspended. This does not establish that all future payloads are resident. A short or pending read must still support asynchronous completion and cancellation.

For each round and reader we also selected calls reaching whole-page p99, then averaged each interval over those same calls. Of 648 SDK tail calls, mean time in execution was 1,014 µs, compared with 2.50 µs transferring all IDs on a page. Execution on the identical SQL replay also averaged 1,014 µs. The SDK execution mean ranged from 397 to 1,500 µs across trial tails, so absolute timings are sensitive to the environment. The stream is a local cost. The data do not explain the end-to-end tail with ID decoding alone.

## Verification and reproduction

The [nine-case matrix](native/summary.json) passed the existing checks against the previous candidate. Under the original repeated-tenant workload, pooled pages allocated 1,637 vs 2,557 B/page (36.0% less). Paired p99 was 5.65% higher than C# this time. The separate matrix is a baseline check and does not measure the causal effect of reuse.

One serial Linux caller in Docker on macOS used PostgreSQL 17.10, .NET 10.0.13 and Npgsql 10.0.3 with auto-prepare enabled. Each diagnostic trial started a fresh client and database, warmed eight rounds, then rotated all four readers for 36 rounds of 512 pages each. The row and ID studies each checked 221,184 measured pages. The six uninstrumented trials checked 442,368. Changes are medians of paired within-round ratios. Per-ID figures are medians of round totals per returned row. Process conditions can correlate rounds.

From the eval checkout root with Python 3.13, set `sdk` to a Cohesive clone containing the three pinned revisions. Fresh runs also need .NET 10 and Docker.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k page_wire
work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --revision dadc2ea6948838280efb9b50ecfe5a71818d8699 --baseline "$probe/page-fields/native" --work "$work/matrix"
for study in distinct-pair page-wire distinct-cross
do
    python3.13 -B "$probe/profile_allocations.py" "$sdk" --study "$study" \
        --baseline "$work/matrix/results" --work "$work/$study"
done
```
