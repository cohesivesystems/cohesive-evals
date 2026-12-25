# Short fields in bounded PostgreSQL pages

[Rebase verification](rebase/README.md) covers SDK `3ed0413a` on `b1d4f786`. The measurements below use the archived pre-rebase revisions.

**Follow-up.** [Balancing assembly loading and call order](rotation/README.md) did not reproduce the earlier repeated-tenant p99 increase across 12 processes. The original measurements and concerns below are preserved.

[SDK #824](https://github.com/cohesivesystems/cohesive/pull/824) reduced **eight-row loop p50 by 4.80% and p99 by 4.44%** against the merged SDK. Whole-page p99 rose 2.08% on the repeated-tenant workload and 0.84% with the SDK positions swapped. It fell 1.68% for distinct tenants. The local gain has not established a whole-page latency improvement.

The [candidate f3c13a03](https://github.com/cohesivesystems/cohesive/commit/f3c13a03b2fefdddcb63b5e96725f5cb472cfe5b) handles a completed short transfer in the same method that selects the scalar decoder. It reads only the exact range of the scratch array. Pending or partial reads still finish asynchronously, oversized fields still use the bounded decoder and integer fallback still works with an undersized scratch buffer. SQL, statement preparation, connection resets and cumulative byte limits are unchanged.

## Where time went

[Field timers](fields/summary.json) on [merged SDK 8749e2cb](https://github.com/cohesivesystems/cohesive/commit/8749e2cbbea7e1e46ce9f70318dc048f316ed691) covered 262,656 rows per reader. The order ID cost the most in each of three trials. A typed C# replay ran the exact generated SQL. It also reads the ID first. The last column uses the original C# fixture.

| Field | SDK ns/row | C# on SDK SQL | C# on original SQL |
| --- | ---: | ---: | ---: |
| Order ID | 206 | 68 | 57 |
| Number | 88 | 51 | 38 |
| Tenant | 79 | 51 | 42 |

The [second probe](stages/summary.json) split the ID cost into four measured intervals. The [SDK markers](sdk.patch) bracket the current stream API and the [client](../page-wire/profile.patch) matches the prior ID study. Times are medians of per-round totals divided by returned rows.

| ID step, ns | First | Second | Third | Combined |
| --- | ---: | ---: | ---: | ---: |
| Position at the non-null field | 22 | 20 | 20 | 21 |
| Select mode, check remaining budget and find previous text | 38 | 34 | 33 | 34 |
| Open stream, check length, charge, read and dispose | 87 | 95 | 87 | 89 |
| Compare, decode and store | 55 | 53 | 52 | 53 |

No ID reads suspended in this fixture. The markers include timing overhead. They identify the largest local interval without assigning the full cost to any one Npgsql call. Among 649 SDK calls at or above their round's p99, execution averaged 160.8 µs and transferring all IDs averaged 0.66 µs. A faster local interval need not move the whole-page tail.

## Interleaved pages

Each reader uses the same one-connector pool in a serial Linux client. `direct` is f3c13a03, `pooled` is 8749e2cb, `folded` is the historical [fda77784](https://github.com/cohesivesystems/cohesive/commit/fda7778420346d45f5b7f49b1a2f06acfeed7d5f) and `csharp` uses typed Npgsql getters. Each trial uses fresh client and PostgreSQL processes. The C# row loop constructs DTOs inside the interval. The SDK projects after its row loop. Whole-page timings include the complete awaited call with no SDK instrumentation.

Each trial has eight warmup rounds and 36 measured rounds. Each reader makes 512 calls per measured round at cursors 512, 1021, 1024 and 0, returning 8, 3, 0 and 8 rows. The client checks page size, order and every value after each timed call. For the size breakdown, both full cursors contribute to a single eight-row sample set in each round. The report uses the median of paired within-round ratios. Negative changes indicate lower latency. Rounds in a process are correlated and short intervals are sensitive to timestamp resolution.

| Interval and tenant | p50 vs merged | p99 vs merged | p99 wins vs merged | p50 vs C# | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Rows only](loops/summary.json) | -2.77% | -3.04% | 75/108 | +161.92% | +69.01% |
| Rows only, 0 rows | +0.00% | +0.00% | 51/108 | +0.00% | -0.60% |
| Rows only, 3 rows | -10.67% | -9.09% | 68/108 | +133.33% | +55.00% |
| Rows only, 8 rows | -4.80% | -4.44% | 70/108 | +156.07% | +69.62% |
| [Repeated](repeated/summary.json) | -0.23% | +2.08% | 95/216 | +3.35% | +3.45% |
| Repeated, 0 rows | -0.50% | +4.08% | 95/216 | +2.00% | +1.54% |
| Repeated, 3 rows | +0.05% | -0.71% | 110/216 | +3.45% | +3.81% |
| Repeated, 8 rows | -0.24% | +2.33% | 94/216 | +4.05% | +5.25% |
| [Repeated, swapped](swapped/summary.json) | +0.18% | +0.84% | 101/216 | +3.85% | +4.27% |
| Repeated, swapped, 0 rows | +0.43% | -0.79% | 114/216 | +3.01% | +2.98% |
| Repeated, swapped, 3 rows | +0.05% | +1.86% | 93/216 | +2.71% | +3.34% |
| Repeated, swapped, 8 rows | -0.11% | -1.29% | 114/216 | +4.54% | +4.51% |
| [Distinct](distinct/summary.json) | -0.33% | -1.68% | 114/216 | +3.33% | +2.26% |
| Distinct, 0 rows | -0.56% | +0.17% | 108/216 | +1.91% | +2.03% |
| Distinct, 3 rows | +0.30% | +0.44% | 105/216 | +2.95% | +2.86% |
| Distinct, 8 rows | -0.17% | -2.65% | 116/216 | +4.21% | +0.56% |

Three instrumented row-loop trials checked 221,184 timed calls. Each whole-page comparison checked 442,368 calls across six trials. Repeated tenants exercise adjacent reuse. The [distinct fixture](../page-wire/distinct.patch) also changes the tenant predicate, so compare readers within one workload.

The original rotation balances position but keeps a fixed cyclic order. After seeing higher p99 for the repeated workload, including empty pages, we [exchanged the two SDK slots](swap.patch) in a follow-up. The swap keeps loading, query contents, checks and reporting order fixed. The two runs used separate processes, so differences can also reflect machine conditions.

Repeated-tenant p99 was higher in all six original trials and four of the six swapped trials. Swapping reduced the observed difference without reversing it overall. For eight-row pages alone, p99 moved from +2.33% to −1.29%. Even empty pages changed from +4.08% to −0.79%, although they skip this decoder. These measurements leave a possible repeated-tenant tail regression unresolved. They do not isolate a single cause. Treat this candidate as a row-loop improvement pending further latency investigation.

| Study | Metric | Paired change vs merged by trial |
| --- | --- | --- |
| loops | p50 | -2.80%, -2.80%, -2.65% |
| loops | p99 | -2.97%, -1.78%, -4.43% |
| repeated | p50 | +0.07%, -0.74%, -0.08%, -0.76%, -0.20%, -0.15% |
| repeated | p99 | +2.51%, +2.48%, +2.91%, +0.96%, +0.70%, +5.99% |
| swapped | p50 | +0.37%, +0.00%, +0.18%, +0.70%, +0.10%, -0.20% |
| swapped | p99 | +2.27%, +0.63%, +1.81%, -2.54%, -2.60%, +2.90% |
| distinct | p50 | -0.14%, -0.55%, -0.34%, -0.58%, -0.34%, -0.59% |
| distinct | p99 | -1.78%, +3.37%, -4.43%, +0.59%, -2.34%, -3.26% |

## Allocation and byte limits

The [native matrix](native/summary.json) measured 1,644 B/page for the candidate versus 2,564 for C#, 35.92% less by paired ratio. The [repeat control](repeat/summary.json) measured 1,642 B/page, 35.97% less. The [size sweep](sizes/summary.json) checked 221,184 one-row pages across three trials with [eight UTF-8 widths and two alphabets](../page-sizes/profile.patch). The widest field plus the other two values exactly fills the 65,536-byte limit. The process-wide counter includes other allocations. The time column compares block means over 128 calls and cannot estimate p99.

| Case | Merged B/page | Candidate B/page | C# B/page | Allocation vs merged | Mean time vs merged |
| --- | ---: | ---: | ---: | ---: | ---: |
| ascii-128 | 2,455 | 2,455 | 3,032 | -0.04% | -0.44% |
| multibyte-128 | 1,800 | 1,800 | 2,566 | -0.11% | -0.76% |
| ascii-129 | 1,736 | 1,735 | 2,505 | -0.08% | +0.27% |
| multibyte-129 | 1,470 | 1,473 | 2,240 | +0.11% | +0.99% |
| ascii-1024 | 3,389 | 3,388 | 4,158 | -0.04% | +1.14% |
| multibyte-1024 | 2,365 | 2,365 | 3,133 | +0.09% | +1.70% |
| ascii-4096 | 9,531 | 9,532 | 10,300 | +0.01% | +0.48% |
| multibyte-4096 | 5,433 | 5,434 | 6,202 | +0.04% | -0.27% |
| ascii-8192 | 18,019 | 18,011 | 19,025 | -0.09% | +0.80% |
| multibyte-8192 | 9,801 | 9,817 | 10,840 | +0.32% | +0.46% |
| ascii-8193 | 18,270 | 18,301 | 19,031 | +0.18% | -2.17% |
| multibyte-8193 | 10,009 | 10,002 | 10,833 | -0.19% | -0.45% |
| ascii-16384 | 34,365 | 34,368 | 35,420 | +0.01% | -0.02% |
| multibyte-16384 | 17,925 | 17,924 | 19,006 | -0.02% | -0.03% |
| ascii-65527 | 133,201 | 133,193 | 133,781 | 0.00% | +0.48% |
| multibyte-65527 | 67,184 | 67,184 | 68,120 | 0.00% | +0.78% |

## Matrix alerts and direct checks

The first control ran substantially slower in absolute terms. Both candidate runs tripped the same two p50 ratio checks against it. The development snapshot `5fc866ef` was local only. Its source tree differed from f3c13a03 only in the regression test and adapter README. The decoder file has the same Git blob `68e42259` in both trees. Its [row comparison](development/loops/summary.json) is kept separately. The candidate runs passed all nine checks against the repeat of the unchanged SDK. The published candidate also passed against the [previously archived matrix](../page-buffer/native/summary.json). The tests reproduce the original alerts without changing thresholds.

| Run | Case | SDK p50 µs | C# p50 µs | SDK vs C# |
| --- | --- | ---: | ---: | ---: |
| [control](control/summary.json) | basket | 170.59 | 139.76 | +33.93% |
| [control](control/summary.json) | siblings | 208.88 | 142.06 | +38.78% |
| [control](control/summary.json) | page | 136.40 | 127.18 | +1.23% |
| [development/matrix](development/matrix/summary.json) | basket | 73.41 | 46.81 | +59.32% |
| [development/matrix](development/matrix/summary.json) | siblings | 110.35 | 66.46 | +63.91% |
| [development/matrix](development/matrix/summary.json) | page | 65.34 | 63.15 | +3.76% |
| [repeat](repeat/summary.json) | basket | 76.28 | 54.88 | +39.73% |
| [repeat](repeat/summary.json) | siblings | 111.61 | 70.22 | +59.02% |
| [repeat](repeat/summary.json) | page | 67.81 | 64.46 | +6.15% |
| [native](native/summary.json) | basket | 73.32 | 45.70 | +57.96% |
| [native](native/summary.json) | siblings | 110.22 | 66.22 | +66.51% |
| [native](native/summary.json) | page | 66.09 | 63.25 | +4.17% |

The two flagged cases read nested collections. The [follow-up client](profile.patch) interleaved them on one connector using the same adapter rotation and checked each line and note outside the timed interval. Three trials each rotated four readers over 36 measured rounds of 128 calls per workload, for 110,592 calls in all. [Paired results](relations/summary.json) follow.

| Workload | p50 vs merged | p99 vs merged | p99 wins vs merged | p50 vs C# | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: |
| basket | -6.52% | -1.49% | 68/108 | +41.68% | +38.99% |
| siblings | +1.10% | +2.08% | 45/108 | +63.94% | +48.42% |

In the direct check, basket p50 was 6.52% lower and sibling p50 was 1.10% higher. Neither showed the 15% relative increase that triggers the matrix alert. Both use nested projections, outside the changed direct-array decoder. The wide variation in absolute times on the same SDK makes the standalone ratios poor estimates of this code change.

## Reproduction

Docker on macOS, Linux .NET 10.0.13, PostgreSQL 17.10 and Npgsql 10.0.3. All timings are native operations with one caller. No HTTP or concurrency claim.

From the eval checkout, replay the archives offline with Python 3.13.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k tail_
```

For new runs, provide Docker, .NET 10 and a Cohesive checkout in `sdk` with the published commits above. The unmodified control and the published candidate are sufficient for the comparisons.

```sh
work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --work "$work/control" --revision 8749e2cbbea7e1e46ce9f70318dc048f316ed691
for study in page-fields page-tail; do
    python3.13 -B "$probe/profile_allocations.py" "$sdk" --study "$study" \
        --work "$work/$study" --baseline "$work/control/results"
done
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --work "$work/native" --revision f3c13a03b2fefdddcb63b5e96725f5cb472cfe5b --baseline "$work/control/results"
for study in tail-pair tail-cross tail-distinct-cross tail-sizes tail-relations tail-swapped; do
    python3.13 -B "$probe/profile_allocations.py" "$sdk" --study "$study" \
        --work "$work/$study" --baseline "$work/native/results"
done
```
