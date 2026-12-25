# Constructing DTOs for pooled PostgreSQL pages

**Compiling the array loop reduced median DTO construction time by 23.1%. Whole-page p99 was 0.58% slower than the previous SDK and 2.2% slower than raw C#.** The direction of the p99 change reversed between the two groups of trials. The native matrix still showed 31% lower allocation than C#.

## Which part of projection takes the longest?

The [previous study](../page-finish/README.md) found that the interval after returning the command to the pool stood out on slow post-execution calls. We split that interval into four parts with [SDK markers](sdk.patch) and a [client timestamp](profile.patch). The [baseline](before/summary.json) used SDK [fff4a042](https://github.com/cohesivesystems/cohesive/commit/fff4a042c5dfb33b5544fd77db770ae45ad796c5). Times below are microseconds per page.

| Interval | p50 | p99 | Mean on slow projections |
| --- | ---: | ---: | ---: |
| Validate every admitted row | 0.125 | 0.500 | 0.91 |
| Allocate the result array and construct DTOs | 0.125 | 0.792 | 1.59 |
| Clear and release the workspace | 0.083 | 0.209 | 0.35 |
| Return to the awaiting client | 0.208 | 0.750 | 1.49 |
| Total projection through return | 0.583 | 1.771 | 4.34 |

Construction had the highest individual p99, closely followed by return. The order varied by trial. The last column follows the same 670 calls at or above their round's p99 for total projection through return, including ties. Stage percentiles are independent and cannot be summed. These measurements do not establish what caused slow database calls. The return interval includes task completion, continuation scheduling and client overhead. At this scale, differences of a single timer tick are hard to interpret.

## SDK change

[fe4ddf34](https://github.com/cohesivesystems/cohesive/commit/fe4ddf3423c0597e2cbb2f57b4215e942f9047bd) compiles the array loop and the DTO constructor together for each prepared shape. This removes the inner delegate call per row. The result still owns its array and DTOs. A complete validation pass precedes user code so a late invalid row can fall back without invoking constructors twice. Cancellation checks, row and byte budgets, command reuse and connection resets are unchanged.

[SDK tests](https://github.com/cohesivesystems/cohesive/blob/fe4ddf3423c0597e2cbb2f57b4215e942f9047bd/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) cover shorter and empty pages after reuse, constructor counts, prior-result ownership, integer widths, late rejection and multi-buffer text.

## Paired projection measurements

The [instrumented comparison](after/summary.json) alternated the candidate and prior tip with identical markers. Absolute times shifted substantially between the initial profile and this run, including on the unchanged SDK. The estimates here pair readers in the same round. Percentages compare time spent per page. Negative values favor the candidate.

| fff4a042 to fe4ddf34 | Previous | Candidate | Paired change | Faster rounds |
| --- | ---: | ---: | ---: | ---: |
| Construction p50 | 0.334 µs | 0.250 µs | −23.1% | 105/108 |
| Construction mean | 0.440 µs | 0.338 µs | −22.8% | 106/108 |
| Construction p99 | 2.417 µs | 2.292 µs | −4.3% | 56/108 |
| Projection through return p50 | 1.917 µs | 1.750 µs | −7.9% | 95/108 |
| Projection through return p99 | 6.771 µs | 6.583 µs | −5.1% | 66/108 |

The main repeatable result is faster median construction. Its paired reduction was 24.9%, 12.9% and 28.4% across the three processes. The per-round arithmetic means provide another check because many calls share a timer tick. Both eight-row cursors improved at p50 (24.9% and 30.0%, each winning 107/108 rounds), as did the three-row cursor (27.2%). The empty cursor, which runs no constructors, had a paired ratio of 1.00.

The tail results were mixed. The combined interval's p99 improved in two processes and regressed by 3.0% in one. Return p99 alone increased by 6.3%, and unchanged stages also moved. The return interval took 3.54 µs at p99 for the candidate, the largest remaining local stage in this run. Extreme observations affect tail averages, including a 4.004 ms construction on the prior tip. We kept all samples.

## Whole-page results

The [six uninstrumented trials](crossover/summary.json) showed no reliable p99 improvement. The first three trials favored the candidate by 1.09% at p99 and the repeat favored the prior SDK by 1.40%. Individual trial changes ranged from −3.40% to +2.44%. The smaller p50 improvement was present in all six trials.

| Whole page, paired latency | p50 | p99 |
| --- | ---: | ---: |
| fe4ddf34 vs fff4a042 | −0.29% (124/216 wins) | +0.58% (107/216 wins) |
| fe4ddf34 vs C# | +3.56% | +2.19% |
| fff4a042 vs C# | +3.76% | +1.50% |

The candidate retained the allocation advantage. All nine cases passed the [native matrix](native/summary.json). The [matched sessions](sessions/sessions.json) compare ordinary pooled reads and retained connections. Unlike the crossover, these runs measure one SDK revision at a time. The matrix has 128 pages per reader per round, so its p99 is the second slowest observation. The matched studies have 512.

| Candidate vs C# | p50 | p99 | SDK B/page | C# B/page |
| --- | ---: | ---: | ---: | ---: |
| Matrix, pooled | +6.4% | +5.4% | 1,765 | 2,555 |
| Matched, pooled | +3.8% | +8.1% | 1,763 | 2,555 |
| Matched, retained | +0.8% | +3.6% | 1,373 | 1,364 |

## Method and controls

One serial Linux client in the Docker VM ran typed page reads against PostgreSQL 17.10 with .NET 10.0.13 and Npgsql 10.0.3. Each trial had a fresh client and database. All four readers shared one provider, one physical pooled connector and normal connection resets. SDKs ran in separate assembly contexts. Each response was checked against the expected length, order and field values outside the timer. The benchmark uses cursors 512, 1021, 1024 and 0, returning 8, 3, 0 and 8 rows respectively.

The baseline rotates [6691cf69](https://github.com/cohesivesystems/cohesive/commit/6691cf695cf2dac666708d56cc7e773753c90697) (`pooled`), [26569643](https://github.com/cohesivesystems/cohesive/commit/26569643c7ae2c3018256cd8ebea7fe6095f5eb4) (`folded`), fff4a042 (`direct`) and C#. The candidate studies rotate fff4a042 (`inline`), 26569643 (`folded`), fe4ddf34 (`direct`) and C#. The client does not assign projection markers to C#, which constructs DTOs as it reads.

Each comparison has eight warmup rounds and 36 timed rounds per process. Each reader occupies each rotation position equally often at each cursor. With 512 calls per reader per round, each three-trial profile checks 221,184 pages. The six-trial uninstrumented comparison checks 442,368. Percentages are medians of paired within-round ratios. Wins count rounds, which share a process and are not independent replications.

## Reproduction

From the eval checkout root, set `sdk` to a Cohesive checkout containing the four published SDK commits above. Collection needs Python 3.13, .NET 10 and Docker. Replay reads the saved raw data and verifies the SDK, patches, binaries, projection intervals and complete rounds.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
study="$probe/page-project"
prior="$probe/page-finish/native"
run_page_study() {
    python3.13 -B "$probe/profile_allocations.py" "$@"
}

# Replay all summaries, the matched trials and rejection tests.
python3.13 -B "$probe/order/test_prepared.py" -k page_projection

# Collect a new series in isolated directories.
work=$(mktemp -d)
run_page_study "$sdk" --study project-base --baseline "$prior" --work "$work/before"
run_page_study "$sdk" --study matrix --baseline "$prior" --work "$work/native" --revision fe4ddf3423c0597e2cbb2f57b4215e942f9047bd
base="$work/native/results"
run_page_study "$sdk" --study project-cross --baseline "$base" --work "$work/crossover"
run_page_study "$sdk" --study project-pair --baseline "$base" --work "$work/after"
for trial in first second third
do
    run_page_study "$sdk" --study page-session --baseline "$base" --work "$work/$trial"
done
```
