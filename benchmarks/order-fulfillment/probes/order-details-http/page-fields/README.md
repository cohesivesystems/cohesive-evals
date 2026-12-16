# Repeated text in bounded PostgreSQL pages

**Pooled page allocation fell from 1,764 to 1,638 B/page, 36.0% below hand-written C#. Row-loop p99 improved 3.2%. Whole-page p99 was effectively unchanged (+0.10% against the merged SDK, 1.65% above C#).** The improvement is local to the reader. Connection resets stayed enabled.

## What contributes to the gap

The [merged SDK control](control/summary.json) measured +2.18% at pooled page p99 relative to hand-written C#. Its trial ratios ranged from 0.961 to 1.125. That spread matters when interpreting differences near 2%. We ran the existing [SQL replay](../page-cost/README.md) and [post-execution breakdown](../page-finish/README.md) before and after the change. The replay verifies identical SQL between the SDK and the typed getter control (`generated`). The other controls are a simplified two-parameter command (`flat`) and the original fixture with a literal tenant (`csharp`).

| Paired stage p99 difference, µs | [Control vs C#](before/cost/summary.json) | Control vs identical SQL in C# | [Candidate vs C#](after/cost/summary.json) |
| --- | ---: | ---: | ---: |
| Setup | +0.77 | +2.25 | +0.27 |
| ExecuteReaderAsync | +4.15 | +0.31 | +1.69 |
| After execution | +4.56 | +4.13 | +3.33 |

Execution dominated elapsed time on calls reaching each round's whole-page p99 (mean 256 µs for the SDK and 238 µs for C#). Its p99 difference against C# swung from −0.58 to +12.63 µs between trials. The clearest local overhead persisted after execution even with identical SQL. [Within that interval](before/finish/summary.json), the largest individual p99 gap was reading rows (+2.50 µs), followed by projection and return (+1.58), releasing inputs and command (+1.29) and closing the reader (+0.29). C# builds DTOs inside its row loop. The SDK projects after reading.

In the [candidate profile](after/finish/summary.json) rows still had the largest stage p99 difference (+1.65 µs), followed by projection and return (+1.00 µs). Both SDK and C# ran faster in that process. The paired reader comparison below controls for this variation.

Individual percentiles do not add up. Among the slowest 1% of *post-execution* calls, projection and return had the larger mean difference (7.50 vs 3.17 µs), ahead of rows (9.68 vs 8.65 µs). The data identify work we can remove in the reader. They do not attribute the entire pooled tail to decoding.

## Field costs and string lifetime

The [SDK markers](sdk.patch) and [client markers](profile.patch) measure each field from acquisition through decoding. The serial client counts adjacent identical tenant references after the read. Per-thread allocation includes only cells completing synchronously. No measured cells suspended. Each figure is the median of round totals divided by rows. The clocks include instrumentation overhead, and the two revisions ran in separate processes.

| Field | [Control ns/row](before/fields/summary.json) | Same SQL in C# | [Candidate ns/row](after/fields/summary.json) | Control → candidate B/row |
| --- | ---: | ---: | ---: | ---: |
| ID | 121.8 | 52.3 | 153.5 | 32 → 32 |
| Number | 75.4 | 41.9 | 84.7 | 0 → 0 |
| Tenant | 81.0 | 45.7 | 78.7 | 32 → 5.05 |

Text accounted for 202.8 of 278.2 ns/row in the control. **ID was the most expensive single field**, but each ID is distinct and must survive in the output. Tenant is the avoidable allocation. In this fixture the same value appears in every row. The candidate shared 221,184 of 262,656 tenant references, all possible adjacent matches. At 32 bytes per string this predicts 128 B/page saved across the cursor mix. ID was slower in the separate candidate profile. Distinct strings still pay for a comparison and need decoding, so workloads with few repeats may see no benefit.

[SDK #812](https://github.com/cohesivesystems/cohesive/pull/812) reads and charges every byte. Short UTF-8 values can reuse a string only on an exact ASCII match at the same ordinal of the preceding row of this page. All other short text goes through strict decoding. No references are cached across pages. Row limits, the 65,536-byte budget, cancellation and connection handling stay in force. [Native coverage](https://github.com/cohesivesystems/cohesive/blob/4d00873163be46454766d797bbe6deb641529c65/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) includes case, prefix, non-ASCII and over-budget inputs.

## Direct comparison

We rotated the candidate (`direct`, [4d008731](https://github.com/cohesivesystems/cohesive/commit/4d00873163be46454766d797bbe6deb641529c65)), the merged SDK (`pooled`, [36bad54a](https://github.com/cohesivesystems/cohesive/commit/36bad54a5189828a7d5fee1747c1835b56d7b740)), an older SDK (`folded`, [26569643](https://github.com/cohesivesystems/cohesive/commit/26569643c7ae2c3018256cd8ebea7fe6095f5eb4)) and hand-written C# in one process per trial. These labels identify revisions. All SDKs use the same pooled Task-based `ReadAsync` path.

The [row-only comparison](loops/summary.json) applied [the same markers](../loop-pair/sdk.patch) from reader acquisition through the last advance. Median round p99 was 2.71 µs vs 2.79 µs for the merged reader and 1.63 µs for C#. The paired reduction was 3.19% (61/108 wins), with trial reductions of 0.88%, 2.73% and 5.53%. Paired p50 fell 1.38%. This comparison excludes reader disposal and deferred projection.

### Whole pages

[Six trials without timing markers inside the reader](crossover/summary.json) cover the entire call. The p99 effect reversed in the confirmation run. The candidate won 107/216 p99 rounds and 124/216 p50 rounds against the merged SDK. A difference this small and inconsistent does not establish an end-to-end speedup.

| Paired comparison | p50 | p99, first three | p99, next three | p99, all six |
| --- | ---: | ---: | ---: | ---: |
| Candidate vs merged SDK | −0.23% | −1.14% | +1.67% | +0.10% |
| Candidate vs C# | +3.21% | +0.92% | +3.65% | +1.65% |
| Merged SDK vs C# | +3.35% | +2.42% | +1.10% | +1.83% |

The separate [nine-case native matrix](native/summary.json) passed the regression checks. The pooled page measured +3.46% p50 and +1.61% p99 vs C#. Allocated bytes fell by 126 B/page (7.2%) from the [control](control/summary.json). Against C# the reduction increased from 30.9% to 36.0% (1,638 vs 2,557 B/page, all 36 rounds lower). Comparing the separate matrix p99 gaps of 2.18% and 1.61% would overstate the evidence for a latency improvement.

The separate [three-trial session control](sessions/sessions.json) rotated blocks of calls and confirmed the pooled allocation result (1,637 vs 2,557 B/page). Pooled p99 came out 2.06% below C# on this schedule. With both readers holding a connection the SDK was 4.60% above C# at p99 and allocated 1,245 vs 1,364 B/page (8.7% less). These controls compare connection lifetimes using the candidate. Only the interleaved comparison above measures the change against the prior SDK in the same process.

## Method and reproduction

One serial Linux caller ran in Docker on a Mac with PostgreSQL 17.10, .NET 10.0.13 and Npgsql 10.0.3. Auto-prepare and normal connection resets were enabled on the single-connector pool. The retained-session controls hold connections deliberately. These are native page reads, outside HTTP. Every page is checked for row count, order and values. The four cursors 512, 1021, 1024 and 0 return 8, 3, 0 and 8 rows.

Each diagnostic or interleaved trial starts a fresh client and database, warms for eight rounds and measures 36 rounds of 512 pages per reader. Each reader appears in each position equally often per cursor. Three trials check 221,184 timed pages across four readers. The uninstrumented whole-page comparison also includes three confirmation trials for 442,368 pages in total. Comparisons are medians of within-round ratios or differences, so ratios can differ from ratios of displayed medians. Rounds in one process are correlated. The [matrix](../matrix/) and [session](../page-session/profile.patch) controls use separate block schedules and process allocation counters.

From the eval checkout root, set `sdk` to a Cohesive clone containing the pinned commits. Collection requires Docker, Python 3.13 and .NET 10. Replay uses only Python and the saved evidence.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k page_fields

run_page_study() {
    python3.13 -B "$probe/profile_allocations.py" "$sdk" "$@"
}
work=$(mktemp -d)
run_page_study --study matrix --revision 36bad54a5189828a7d5fee1747c1835b56d7b740 \
    --baseline "$probe/return-path/native" --work "$work/control"
run_page_study --study matrix --revision 4d00873163be46454766d797bbe6deb641529c65 \
    --baseline "$work/control/results" --work "$work/native"
for side in control native
do
    for phase in cost finish fields
    do
        run_page_study --study "page-$phase" --baseline "$work/$side/results" --work "$work/$side-$phase"
    done
done
for study in field-pair field-cross
do
    run_page_study --study "$study" --baseline "$work/native/results" --work "$work/$study"
done
for trial in first second third
do
    run_page_study --study page-session --baseline "$work/native/results" --work "$work/$trial"
done
```
