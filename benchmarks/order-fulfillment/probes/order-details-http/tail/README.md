# Order Details at 32 clients

The [socket follow-up](../io/README.md) separates server durations and worker handoffs and tests concurrent connection reuse.

**The earlier 60.8% p99 gap to C# did not repeat under sustained load.** With unchanged binaries, longer 32-client batches put Cohesive 1.2% ahead of C# on paired p99. The slowest requests in both readers spent about 83% of their time awaiting the PostgreSQL reader. The evidence does not establish a persistent SDK scheduling problem.

[SDK #686](https://github.com/cohesivesystems/cohesive/pull/686) now reuses suspended async state for two internal operations. At 32 clients that saved **205 allocated bytes per request** and won the allocation comparison in all 36 rounds. There was no clear p99 win. Against the previous SDK the median paired p99 fell 1.6%, while p99 across all individual observations rose 2.5%. Against C#, paired p99 was 5.1% higher in this run.

## Why the original 60.8% gap changed

The [original sweep](../allocation/README.md#eight-child-concurrency) took 18 short 32-client batches per reader, interleaved with 1, 8 and 64 clients. Each batch's nearest-rank p99 is determined by its 21st slowest response out of 2,048. The median of paired p99 ratios gave **+60.8% versus C#**. Combining all 36,864 requests per reader first gives 4.119 versus 3.584 ms, or **+14.9%**. Both figures use exactly the same requests. One weights matched rounds and the other weights individual observations. A few bursts can shift the batch percentile past a different part of the distribution.

We then held the load at 32 clients and repeated the [unchanged builds](../allocation/serial/readers.json) with 8,192 requests per batch, 12 balanced rounds per trial and three fresh trials. The old SDK's paired p99 was **1.2% below C#**, winning 19/36 rounds. Pooling all 294,912 requests per reader first gives 2.664 versus 2.445 ms, **8.9% above C#**. The trials took place at different times and used different batch lengths and load histories. They cannot identify one historical cause.

| Previous SDK vs C# | Paired p99 | Combined p99 | Paired p99 by trial |
| --- | ---: | ---: | ---: |
| Original mixed load | +60.8% | +14.9% | −4.6% / +51.4% / +72.8% |
| Sustained 32, prior builds | −1.2% | +8.9% | −6.5% / −19.6% / +7.7% |

The [aggregation check](sensitivity.json) includes each batch percentile and the combined p99 per trial. All samples remain in the archive.

## Where slow requests spent their time

A separate [diagnostic build](../profile_tail.py) used the previous SDK, its C# control and a second copy of the identical SDK binaries with the worker minimum raised to at least 64. Each ran 73,728 checked requests in 18 batches at 32 clients. We selected all requests at or above their own batch p99 and **then** averaged the stages of those same requests. Each reader contributed 738 such observations. The following are means in µs for this slow subset. They are not separate percentiles.

| Reader | Client to middleware | Setup | Dispatch | Await reader | Read rows | Finish | Response | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C# | 441 | 27 | 9 | 5,131 | 1 | 12 | 564 | 6,186 |
| Previous | 402 | 23 | 13 | 5,380 | 38 | 17 | 600 | 6,473 |
| Previous with higher worker minimum | 308 | 48 | 9 | 4,950 | 2 | 4 | 436 | 5,757 |

The [stage measurements](diagnostic/stages.json) put 83.1% of the previous SDK's slow-request mean and 82.9% of C#'s inside the wait for `ExecuteReaderAsync` to resume. The SDK averaged 249 µs longer there out of a 287 µs difference in total time. This interval spans PostgreSQL, socket transport, driver processing and resumption. The timers cannot assign it to any one of them. Setup includes middleware and command construction. Finish spans the end of row iteration to response start, including JSON. Response includes diagnostic headers, transfer and client scheduling.

Only 4 of 73,728 SDK execution tasks were already complete at dispatch. 68,203 resumed on a thread different from the one at middleware entry. Thread changes alone do not measure queue delay. The [scheduler probe](TailTiming.cs.in) queued one independent global work item per 32 requests. The p99 of those 2,304 waits was 112 µs versus 85 µs for C#. None was still pending at response start. These are proxies for worker availability. The SDK recorded a server GC pause increase on 65 of 738 slow requests, and C# on 44 of 738.

The [worker control](diagnostic/summary.json) raised the observed mean worker count from 21.9 to 29.7. Paired p99 changed by −10.9% (11/18 wins) but varied from +12.2% to −37.5% by trial, with throughput up only 0.2%. The SDK leaves the host's thread pool alone. Diagnostic runs add async-local state, timestamps, queue samples and a response header, so we report them separately from the uninstrumented comparisons.

## SDK change

The [previous allocation profile](../allocation/serial/traces/scratch.json) sampled two separate async state machines in `PostgresNpgsqlExecution.ProjectAsync` and `ConsumeRowsAsync`. Both suspend around the same database operation. [Commit 51b28dc4](https://github.com/cohesivesystems/cohesive/commit/51b28dc41cfe16730f31d602d41f10685c02992a) uses the .NET pooling async method builder for these two internal methods. Each returned `ValueTask` has one consumer and is awaited exactly once. The public reader still returns an ordinary task. The change leaves cancellation, command lifetime, result ownership and connection policy intact.

The [native regression test](https://github.com/cohesivesystems/cohesive/blob/51b28dc41cfe16730f31d602d41f10685c02992a/src/Cohesive.Tests/Postgres/PostgresSingletonProjectionTests.cs) runs 32 callers through four connections. Each cancels after one row, hits a row limit on another call, and checks the next successful read for correct values and ambient context.

A separate [allocation trace](traces/summary.json) measured 24,000 serial eight-child requests per reader. Process counters fell from 8,581 to 8,240 bytes per request. The two targeted state machines accounted for 92 allocation samples before reuse and 21 after. Their estimated combined contribution fell from about 409 to 93 bytes per request. These site estimates come from sampling. The process totals are measured independently, and the serial trace cannot quantify reuse under contention.

## Sustained 32 clients

The uninstrumented final comparison measured 884,736 responses in three trials. Each trial had 12 rounds of 8,192 requests per reader. **Previous** is [e168de60](https://github.com/cohesivesystems/cohesive/commit/e168de6084d35595d0f70d8c4308483aa16abd0c) and **Recycled** is [51b28dc4](https://github.com/cohesivesystems/cohesive/commit/51b28dc41cfe16730f31d602d41f10685c02992a). The baseline and final suites ran at different times, with higher absolute latency for all readers in the latter. Only the final suite compares both SDK revisions within each round.

| Clients | Reader | Requests/s | p50 µs | p95 µs | p99 µs | Bytes/request | GC 0/1/2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 32 | C# | 25,649 | 1,129 | 1,863 | 3,438 | 6,579 | 12 / 6 / 1 |
| 32 | Previous | 24,791 | 1,183 | 1,910 | 3,567 | 9,142 | 18 / 9 / 3 |
| 32 | Recycled | 24,476 | 1,182 | 1,900 | 3,619 | 8,937 | 18 / 9 / 3 |

| Clients | Recycled vs | Throughput | p50 | p95 | p99 | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 32 | Previous | +1.2% (20/36) | ≈0.0% (18/36) | +0.9% (16/36) | −1.6% (18/36) | −2.2% (36/36) |
| 32 | C# | −3.9% (12/36) | +3.4% (10/36) | +0.8% (16/36) | +5.1% (17/36) | +35.9% (0/36) |

| Clients | Recycled vs | Throughput by trial | p99 by trial |
| ---: | --- | ---: | ---: |
| 32 | Previous | −0.5% / +0.1% / +2.5% | −1.7% / +8.9% / −10.1% |
| 32 | C# | −3.4% / +0.7% / −4.6% | −8.6% / −10.3% / +28.0% |

Independent medians and paired ratios disagree in direction for some metrics. The new SDK won 18 of 36 p99 comparisons against Previous. Across all individual requests, p99 moved from 3,621 to 3,712 µs. Both SDK processes recorded the same total number of collections by generation. The consistent gain is fewer allocated bytes.

## Mixed load

We repeated the original schedule with all three readers. This added 442,368 checked responses across 18 rounds per load, in batches of 2,048. The new SDK allocated fewer bytes in every comparison against Previous, at every load. At 32 clients it delivered 3.8% fewer requests per second and p99 rose 5.9%. At 64 clients p99 rose 16.0% against Previous and 43.6% against C#. The direction of the 64-client change against Previous varied across trials. This run gives no basis for claiming a high-load latency improvement.

| Clients | Reader | Requests/s | p50 µs | p95 µs | p99 µs | Bytes/request | GC 0/1/2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | C# | 2,386 | 372 | 674 | 864 | 6,404 | 2 / 1 / 0 |
| 1 | Previous | 2,495 | 373 | 587 | 730 | 8,583 | 3 / 3 / 0 |
| 1 | Recycled | 2,189 | 422 | 673 | 845 | 8,254 | 3 / 3 / 0 |
| 8 | C# | 10,995 | 676 | 1,002 | 1,393 | 6,472 | 3 / 2 / 0 |
| 8 | Previous | 10,365 | 709 | 975 | 1,717 | 8,972 | 2 / 0 / 0 |
| 8 | Recycled | 10,532 | 716 | 967 | 1,643 | 8,663 | 0 / 0 / 0 |
| 32 | C# | 25,339 | 1,157 | 1,972 | 2,977 | 6,582 | 1 / 0 / 0 |
| 32 | Previous | 25,136 | 1,152 | 1,856 | 2,764 | 9,137 | 1 / 0 / 0 |
| 32 | Recycled | 23,776 | 1,196 | 1,973 | 3,106 | 8,950 | 3 / 0 / 0 |
| 64 | C# | 34,773 | 1,667 | 2,585 | 3,546 | 6,625 | 0 / 0 / 0 |
| 64 | Previous | 33,487 | 1,720 | 2,972 | 5,043 | 9,197 | 4 / 2 / 2 |
| 64 | Recycled | 32,544 | 1,708 | 2,897 | 4,971 | 9,045 | 0 / 0 / 0 |

| Clients | Recycled vs | Throughput | p50 | p95 | p99 | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Previous | −3.3% (6/18) | +2.3% (7/18) | +9.9% (6/18) | +8.5% (5/18) | −3.8% (18/18) |
| 1 | C# | −4.9% (5/18) | +6.5% (4/18) | +7.5% (6/18) | +5.4% (8/18) | +28.9% (0/18) |
| 8 | Previous | +0.5% (9/18) | −0.4% (9/18) | −0.3% (9/18) | −8.1% (11/18) | −3.4% (18/18) |
| 8 | C# | −4.1% (4/18) | +4.1% (3/18) | +1.1% (7/18) | +7.4% (8/18) | +33.8% (0/18) |
| 32 | Previous | −3.8% (6/18) | +4.0% (5/18) | +5.3% (8/18) | +5.9% (8/18) | −2.0% (18/18) |
| 32 | C# | −1.8% (8/18) | −0.5% (10/18) | +1.1% (8/18) | +5.6% (7/18) | +36.1% (0/18) |
| 64 | Previous | −1.8% (8/18) | −1.5% (11/18) | −2.2% (9/18) | +16.0% (8/18) | −1.6% (18/18) |
| 64 | C# | −11.6% (4/18) | +6.3% (4/18) | +8.4% (6/18) | +43.6% (6/18) | +36.4% (0/18) |

<details>
<summary>Throughput and p99 changes by trial</summary>

| Clients | Recycled vs | Throughput by trial | p99 by trial |
| ---: | --- | ---: | ---: |
| 1 | Previous | +0.9% / −7.8% / −6.6% | −0.4% / +7.9% / +21.3% |
| 1 | C# | −1.4% / −2.8% / −18.3% | −15.3% / −5.5% / +23.7% |
| 8 | Previous | +4.4% / +3.3% / −0.9% | −4.8% / −17.0% / −4.0% |
| 8 | C# | −0.2% / −4.7% / −3.2% | −2.6% / +20.4% / −3.6% |
| 32 | Previous | −2.0% / −15.1% / +1.7% | −18.7% / +58.4% / −1.4% |
| 32 | C# | +6.7% / −11.5% / −4.4% | −27.0% / +38.7% / +28.8% |
| 64 | Previous | −2.7% / +8.7% / −2.1% | +20.9% / −31.6% / +51.1% |
| 64 | C# | −12.1% / −8.2% / +2.7% | +70.1% / +14.1% / +28.3% |

</details>

## Serial HTTP and correctness

The serial rerun verified 97,200 complete responses. Eight-child allocation fell from 8,590 to 8,245 bytes per request, versus 6,412 for conventional C#. Paired eight-child latency was essentially unchanged. The two 512-child cases moved in opposite directions.

| Children | C# (µs) | Previous (µs) | Recycled (µs) | Recycled vs Previous | Recycled vs C# | Previous vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 308.9 | 325.7 | 328.8 | −0.1% (19/36) | +3.9% (9/36) | +5.1% (7/36) |
| 512 sequential | 713.7 | 706.6 | 676.0 | −1.2% (21/36) | −3.1% (29/36) | −1.5% (24/36) |
| 512 random hex | 757.7 | 768.3 | 735.5 | +1.1% (15/36) | −0.2% (18/36) | −2.3% (22/36) |

<details>
<summary>Paired changes, latency, application CPU and managed allocations by trial</summary>

| Children | Recycled vs Previous | Recycled vs C# | Previous vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −3.5% / +0.2% / −0.9% | +1.1% / +5.4% / +1.9% | +11.0% / +5.1% / +3.2% |
| 512 sequential | −7.0% / −1.2% / +0.2% | −4.9% / −2.3% / −4.0% | −0.7% / −1.0% / −2.5% |
| 512 random hex | −4.1% / +1.8% / +1.9% | +0.3% / −1.6% / +2.9% | +0.3% / −4.2% / −0.9% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 354 / 283 / 420 | 426 / 343 / 446 | 6,408 / 6,405 / 6,422 |
| 8 sequential | Previous | 402 / 300 / 344 | 475 / 376 / 445 | 8,594 / 8,586 / 8,590 |
| 8 sequential | Recycled | 381 / 300 / 378 | 461 / 370 / 457 | 8,248 / 8,245 / 8,242 |
| 512 sequential | C# | 823 / 605 / 825 | 1,017 / 789 / 959 | 129,208 / 129,267 / 129,295 |
| 512 sequential | Previous | 832 / 591 / 778 | 957 / 756 / 954 | 102,476 / 102,530 / 102,499 |
| 512 sequential | Recycled | 783 / 590 / 738 | 952 / 759 / 880 | 102,135 / 102,217 / 102,155 |
| 512 random hex | C# | 822 / 641 / 819 | 962 / 792 / 901 | 160,641 / 160,661 / 160,793 |
| 512 random hex | Previous | 884 / 600 / 841 | 1,046 / 841 / 994 | 123,097 / 123,158 / 123,125 |
| 512 random hex | Recycled | 844 / 622 / 911 | 1,012 / 863 / 992 | 122,762 / 122,875 / 122,761 |

</details>

Three fresh trials ran 12 balanced rounds each with one persistent HTTP client, one pooled connector per host, 3,000 warmups and 300 requests per batch. Each service's generic prepared count increased from 2,994 to 13,794 with the custom count unchanged at five. [Guard checks](serial/guard/checked.json) cover strict projection, transactions and row and byte limits. [Boundary checks](serial/boundaries/checked.json) cover Details and Availability at and above the 1,000,000-byte limit. Both SDK readers kept the two-column [primary-key lookup](serial/first/plans.json).

## Method and environment

The [recipe](../../../../../cohesive_evals/order_details/experiments.py) exports pinned SDK commits. Ordinary pooling and the inlined two-parameter SQL stay the same. The final SDK hosts differ only in their adapter DLL. Each disposable PostgreSQL instance held 35,805 shuffled reservations across 4,102 orders with a plain reservation order index.

The [load client](../allocation/Client/Program.cs) uses persistent HTTP/1.1 connections with one outstanding request per worker. All concurrency trials used separate Kestrel processes and PostgreSQL instances, with 64 connections per service. The [verifier](../../../../../cohesive_evals/order_details/load.py) checks backend identity and exact prepared execution counts across the entire pool. Initial service warmup and full-pool warmup precede timing. Status and all 621 response bytes are checked after each latency measurement. Throughput includes those checks, starting the batch and waiting for the last worker. GC totals count application collections during measured batches, grouped by generation.

Absolute results use medians across batches. Paired percentages take the median of ratios within the same rotated round, minus one. Counts are wins for the first reader. Lower latency and allocation, and higher throughput, are better. Individual medians can rank readers differently from paired ratios. Each trial alternates reader order by rotation and reversal. Closed-loop measurements cannot predict queueing under a fixed external arrival rate.

Apple M5 Max, 18 logical CPUs, 128 GiB RAM, arm64 macOS 27.2.1. The client and services ran on the host. Docker Engine 29.9.2 had 18 CPUs and 7.75 GiB RAM available to the Linux VM. The machine was shared with other processes and containers. The suites ran sequentially. Machine load varied across studies, so compare readers within each run. The same `postgres:17.10-alpine3.24` image was used throughout, with ID `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. Release builds used .NET SDK 10.0.402, runtime 10.0.13 and Npgsql 10.0.3. The launcher used Python 3.13.12 and Node 26.3.1.

## Evidence

| Comparison | Raw inputs and samples | Results |
| --- | --- | --- |
| Original 32-client result | [Earlier sweep](../allocation/serial/concurrent) | [Sensitivity](sensitivity.json) |
| Longer baseline | [Three trials](baseline) | [Batch comparisons](baseline/summary.json) |
| Wait instrumentation | [Inputs](diagnostic/inputs.json) · [Samples](diagnostic) | [Slow requests](diagnostic/stages.json) · [Worker control](diagnostic/summary.json) |
| Final serial | [Pins](serial/sdk.json) · [Readers](serial/readers.json) · [Trials](serial) | [Serial comparison](serial/summary.json) |
| Sustained 32 clients | [Three trials](long) | [Batch comparisons](long/summary.json) |
| Mixed load | [Three trials](mixed) | [Batch comparisons](mixed/summary.json) |
| Allocation sites | [Previous](traces/scratch.json) · [Recycled](traces/recycled.json) | [Trace totals](traces/summary.json) |

## Reproduce

From the evaluation root with Python 3.13, replay the saved trials offline.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py"
python3.13 -B "$probe/profile_tail.py" "$probe/tail"
```

For new runs, set `COHESIVE_SDK` using the [published SDK instructions](../README.md#published-sdk-inputs). Use the same exports as above. The baseline can also use the original completed `--allocation` directory. The diagnostic launcher builds independent copies from the pinned Git export.

```sh
docker pull postgres:17.10-alpine3.24
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/old" --allocation
python3.13 -B "$probe/profile_tail.py" "$work/baseline" --study baseline --prepared "$work/old"
python3.13 -B "$probe/profile_tail.py" "$work/diagnostic" --study diagnostic --sdk "$COHESIVE_SDK"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --async-state
for study in long mixed traces; do
  python3.13 -B "$probe/profile_tail.py" "$work/$study" --study "$study" --prepared "$work/serial"
done
```

The serial launcher stores results in `results/`. Other runs write `concurrent/` or `traces/` beneath their workspace. The archive preserves the JSON and compressed per-request timings, excluding scratch builds, raw runtime traces and service logs.
