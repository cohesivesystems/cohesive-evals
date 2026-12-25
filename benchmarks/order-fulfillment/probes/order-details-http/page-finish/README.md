# Pooled page reads after execution

**The compiled row loop improved by 7.9% at p50 and 10.9% at p99. Full-page latency was essentially unchanged.** In six interleaved trials the new reader was 2.1% behind hand-written C# at p99. The native matrix measured 31.0% fewer allocated bytes per page than C# with connection resets enabled.

## What happens after reader acquisition

The [previous crossover](../page-cost/README.md) put pooled p99 3.1% above C#. To break down the remaining local costs, the [SDK markers](sdk.patch) and [client markers](profile.patch) split the interval after `ExecuteReaderAsync` into four parts. We ran the same [four readers](../page-cost/README.md#where-the-earlier-43-gap-came-from) before and after the change, including a typed C# replay of the SDK's exact SQL. Every reader checks the same order, length and DTO values. Replay also checks that all four statements are unchanged.

| Interval | Compiled SDK reader | Original C# reader |
| --- | --- | --- |
| Rows | Check width and row count, read and decode into the page buffer | Read typed fields and build DTOs in a list |
| Close | Dispose reader and return the connection | Same |
| Release | Clear inputs, detach preparation state and return the command | Two adjacent timestamps |
| Project | Validate and construct DTOs, release workspace and return to caller | Convert list to array, dispose command and return |

All runs used one serial Linux caller in the Docker VM, PostgreSQL 17.10, .NET 10.0.13 and Npgsql 10.0.3. The pooled comparison used one physical connector, auto-prepare and normal resets. These are native typed pages. They do not measure HTTP or concurrent load.

Each diagnostic used three fresh client and database pairs. Eight warmup rounds preceded 36 timed rounds of 512 pages per reader per process, or 221,184 checked pages per revision. The readers rotated through each position at each cursor. The tables use medians of paired within-round differences or ratios. The total uses summed durations per call before taking p99. Separate stage percentiles do not add up to the total. The release interval can be below clock resolution for C#, so we report differences only.

The [baseline profile](before/summary.json) found the largest individual p99 difference in the row loop in all three trials (+1.29, +2.75 and +1.38 µs). At p50 the eight-row cursor 512 took 1.88 µs versus 0.63 µs in C#. At the empty cursor the paired median ratio was 1.00. Even the C# replay of identical generated SQL was 1.25 µs quicker at row-loop p99.

| SDK minus C#, paired p99 in µs | [26569643](before/summary.json) | [fff4a042](after/summary.json) |
| --- | ---: | ---: |
| Rows | +1.54 | +1.56 |
| Close | +0.21 | +0.27 |
| Release | +0.50 | +0.58 |
| Project | +0.88 | +1.10 |
| Total after execution | +2.83 | +3.27 |

The separate runs show no improvement in total post-execution p99. Looking specifically at calls at or above each round's p99 for the **entire post-execution interval** tells a different story from ranking individual stage percentiles. In the baseline, mean projection and return took 3.79 µs for the SDK versus 1.71 µs for C#. Mean row time was 6.58 versus 5.47 µs. The candidate's projection and return averaged 6.02 versus 2.11 µs in that tail. This makes validation, construction and workspace cleanup worth separating next. The data do not attribute whole-request tail events to a single local stage.

## Testing row continuations

[fff4a042](https://github.com/cohesivesystems/cohesive/commit/fff4a042c5dfb33b5544fd77db770ae45ad796c5) handles completed field headers and payloads inline. Pending operations resume at the same ordinal and are awaited exactly once. The existing field decoder enforces the cumulative byte limit. A [native test](https://github.com/cohesivesystems/cohesive/blob/fff4a042c5dfb33b5544fd77db770ae45ad796c5/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) checks a 128 KiB UTF-8 value followed by other fields and a second row, including rejection one byte below the required budget and a subsequent successful read.

The two comparisons below alternate four readers within each round on the same pool. `pooled` is [6691cf69](https://github.com/cohesivesystems/cohesive/commit/6691cf695cf2dac666708d56cc7e773753c90697), `folded` is the previous tip [26569643](https://github.com/cohesivesystems/cohesive/commit/26569643c7ae2c3018256cd8ebea7fe6095f5eb4), `direct` is fff4a042 and `csharp` is hand-written C#. Each comparison uses the same warmup and rotation as the diagnostic. The two recent SDKs execute identical SQL.

The [before and after profiles](after/summary.json) used different processes. To isolate the row change we applied [identical clock markers](../loop-pair/sdk.patch) to all three adapters, then timed the row interval in the [same rotating client](../loop-pair/profile.patch). The [three paired trials](loops/summary.json) checked 221,184 pages. This measures the row loop from reader acquisition to the final advance, excluding reader disposal and the SDK's deferred projection.

| Row loop | 26569643 | fff4a042 | C# | Paired change vs 26569643 | Wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | 1.583 µs | 1.459 µs | 0.583 µs | −7.9% | 108/108 |
| p99 | 3.313 µs | 3.063 µs | 1.708 µs | −10.9% | 87/108 |

The p99 reduction was 7.8%, 17.9% and 7.7% across the three trials. Directly pairing the SDKs isolates a small but consistent local gain. The extra continuation code is confined to compiled page reads. It leaves SQL generation, row admission, cancellation and connection handling unchanged.

## End-to-end latency and allocation

The [six uninstrumented trials](crossover/summary.json) checked 442,368 pages in 216 paired rounds. The first three trials favored fff4a042 by 0.22% at p99. The next three favored 26569643 by 0.16%. Against 26569643 the candidate won 109 p99 rounds and 106 p50 rounds. There is no clear end-to-end improvement.

| Interleaved comparison | p50 | p99 |
| --- | ---: | ---: |
| fff4a042 vs 26569643 | +0.04% | −0.16% |
| fff4a042 vs C# | +3.31% | +2.07% |
| 26569643 vs C# | +3.35% | +2.98% |
| 6691cf69 vs C# | +5.33% | +3.97% |

Ratios are paired directly. Subtracting two median gaps to C# does not estimate the change between the SDKs. Rounds share processes and connections, so the win counts are descriptive.

All nine [matrix cases](native/summary.json) passed. The [matched trials](sessions/sessions.json) also measured retained sessions. The matrix uses 128 pages per round, making p99 sensitive to the second slowest call. It ranged from +10.8% to −12.5% against C# across the three page trials. The matched and interleaved comparisons use 512 pages per reader per round.

| Candidate vs C# | p50 | p99 | SDK B/page | C# B/page |
| --- | ---: | ---: | ---: | ---: |
| Matrix, pooled | +4.8% | −5.9% | 1,763 | 2,554 |
| Matched, pooled | +2.8% | +1.8% | 1,768 | 2,561 |
| Matched, retained | +0.5% | +1.2% | 1,373 | 1,364 |

## Reproduction

From the eval checkout root, set `sdk` to a Cohesive checkout containing the three published SDK commits above. Collection needs Python 3.13, .NET 10 and Docker. Replay reads the saved raw data and verifies the SDK, patches, binaries, statements, plans and complete rounds.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
study="$probe/page-finish"
prior="$probe/page-cost/native"
run_page_study() {
    python3.13 -B "$probe/profile_allocations.py" "$@"
}

# Replay all summaries, the matched trials and rejection tests.
python3.13 -B "$probe/order/test_prepared.py" -k page_finish

# Collect a new series in isolated directories.
work=$(mktemp -d)
run_page_study "$sdk" --study page-finish --baseline "$prior" --work "$work/before"
run_page_study "$sdk" --study matrix --baseline "$prior" --work "$work/native" --revision fff4a042c5dfb33b5544fd77db770ae45ad796c5
base="$work/native/results"
run_page_study "$sdk" --study loop-pair --baseline "$base" --work "$work/loops"
run_page_study "$sdk" --study finish-cross --baseline "$base" --work "$work/crossover"
run_page_study "$sdk" --study page-finish --baseline "$base" --work "$work/after"
for trial in first second third
do
    run_page_study "$sdk" --study page-session --baseline "$base" --work "$work/$trial"
done
```
