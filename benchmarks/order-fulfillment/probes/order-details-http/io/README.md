# Order Details socket delivery and concurrent sessions

The [burst follow-up](../burst/README.md) checks simultaneous delays on idle databases and measures the cost of bounding active reads.

**At sustained 32-client load, the opt-in session increased throughput by 12.7% and reduced median latency by 10.8% against ordinary SDK pooling.** The median paired p99 fell 16.7% across 36 rounds. Combining all requests first gives a 1.4% increase in p99. The lease helped typical requests and typical rounds. It did not eliminate bursts.

The socket wait dominated in both applications. We isolated one avoidable cost inside that wait. The reset sent on a reused connection added 176 bytes to each reply and often required a second receive. The SDK now lets a caller reserve multiple connections for one bounded group of independent reads.

## What the socket probes measured

The [earlier study](../tail/README.md) located most of the slow-request time inside `ExecuteReaderAsync`. We repeated that lookup on [51b28dc4](https://github.com/cohesivesystems/cohesive/commit/51b28dc41cfe16730f31d602d41f10685c02992a) with the same conventional C# control. All diagnostic measurements used 32 closed-loop clients, eight rounds of 4,096 requests per reader per trial and three trials. The four hosts processed 393,216 checked responses with PostgreSQL duration logging and another 393,216 without it.

The [probe](TailTiming.cs.in) wraps only the read stream of each connector in the disposable fixture. It times every receive up to the return of `ExecuteReaderAsync`. The stock scheduling control uses Npgsql's ordinary worker delivery. To measure the handoff separately, the other hosts request inline socket completions, record the receive timestamp, then yield to a worker before returning bytes to Npgsql. The two SDK modes use the same DLLs. These hooks depend on private .NET 10 and Npgsql 10.0.3 members and are absent from the SDK and final benchmark.

This is a controlled measurement of the cost of handing work to a worker. The stock control's receive time already includes worker dispatch. The split probe changes that dispatch, so its timings cannot recover the exact production queue delay. In the logged split SDK run, zero asynchronous receives resumed initially on a pool worker. One did in the unlogged run. The stock SDK recorded 141,782 and 134,568 such completions respectively. Synchronous reads require no handoff.

The [collector](../profile_io.py) uses each backend's process ID and the order of requests on that connection to match PostgreSQL's reset, bind and execute durations between pool inspections. It checks the exact statement and reconciles each connection with the prepared counters. No synchronized host and VM clocks are needed. Only normalized durations in microseconds are retained from the logs.

### Logged measurements

Times below are means in µs over the same requests. For each reader, the first population covers 98,304 requests. The second contains the 984 requests at or above their batch's HTTP p99. PostgreSQL durations overlap the client-side intervals. Do not add them to the socket wait.

| Population | Reader | HTTP | Dispatch | Socket waits | Handoff | Provider remainder | PG reset | PG bind | PG execute |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All | C# split | 1,288 | 8 | 1,062 | 32 | 2 | 22 | 21 | 32 |
| All | SDK stock scheduling | 1,318 | 8 | 1,102 | included | 2 | 22 | 21 | 38 |
| All | SDK split | 1,342 | 9 | 1,094 | 38 | 3 | 23 | 21 | 38 |
| All | SDK split, reset disabled | 1,172 | 8 | 962 | 19 | 1 | 0 | 25 | 37 |
| Slow | C# split | 6,152 | 8 | 5,552 | 102 | 3 | 31 | 122 | 43 |
| Slow | SDK stock scheduling | 6,296 | 21 | 5,349 | included | 10 | 26 | 27 | 42 |
| Slow | SDK split | 6,283 | 41 | 5,237 | 227 | 3 | 35 | 30 | 44 |
| Slow | SDK split, reset disabled | 4,327 | 8 | 3,231 | 71 | 2 | 0 | 36 | 52 |

Dispatch runs from command execution to the first receive. Socket waits sum all reads. Handoff includes the explicit yields. Provider remainder covers intervening work and completion through resuming the caller. HTTP also includes setup, row processing, JSON and response delivery. The mean of dispatch plus socket waits less measured server durations was **5,169 µs** in the slow SDK split subset. It includes backend scheduling, unmeasured server work, logging, Docker forwarding, transport and event notification. It cannot be attributed solely to the network. The long wait is common to both implementations.

### What changed when we removed the reset

Npgsql normally prepends a session reset to a prepared lookup after pool reuse. In the split SDK, the first receive contained either 176 bytes or the complete 777 bytes. Without detailed logging, 44,228 of 98,304 requests (45.0%) required more than one read. With logging, 50,479 (51.3%) did. In a disposable, single-principal control using `No Reset On Close`, the same lookup received 601 bytes in one read every time. The control changes both PostgreSQL work and response delivery. A second read does not imply a second client request or a full extra round trip.

| Diagnostic control vs SDK split | Throughput | p50 | p95 | p99 | p99 by trial |
| --- | ---: | ---: | ---: | ---: | ---: |
| Logging on | +10.6% | −8.8% | −10.9% | −12.9% (17/24) | −7.1% / −15.2% / −19.2% |
| Logging off | +9.5% | −8.3% | −6.4% | −10.7% (15/24) | +8.3% / −11.1% / −26.9% |

Without logging, the slow SDK split requests averaged 4,351 µs in receives and 103 µs in handoff. The mean receive wait fell to 3,404 µs in the control. This identifies a removable contributor within the largest measured interval. Most of the wait remains. Disabling resets on a shared data source risks leaking session state between users.

## SDK change

[Commit 7319d238](https://github.com/cohesivesystems/cohesive/commit/7319d23869a4feb7fe058b4ba6a6c6a76c3b6059) adds `OpenParallelKeyedWebJsonSessionAsync`. Within one bounded, trusted operation, it reserves a fixed set of connections and gives each read exclusive use of one until its command finishes. This amortizes pool resets while preserving a fresh SQL execution per call. The ordinary reader and its reset policy are unchanged.

```csharp
await using var session = await details.OpenParallelKeyedWebJsonSessionAsync(
    2, omitRepeatedFields: false, inferPresence: true, cancellationToken: token);
var results = await Task.WhenAll(
    session.ReadAsync("order-a", token),
    session.ReadAsync("order-b", token));
```

The caller must bound concurrency and dispose after all reads finish. Calls above capacity fail immediately. Cancellation and projection failures release the slot. Acquisition failure releases partial leases. A broken connection requires ending the session. Slots retain server state until disposal and occupy pool capacity even when idle. The benchmark has a dedicated database and pool per reader. Applications sharing a pool should leave room for other operations and avoid competing group acquisitions.

## Uninstrumented comparison

All three final comparisons use the [published adapter](serial/readers.json) at `7319d238`. The Cohesive hosts have [identical binaries and SQL](serial/first/prepared.json). **Pooled** rents and returns a connector on every request. **Leased** uses the new API. **C#** is the conventional application with ordinary pooling. Only Cohesive changes connection lifetime here. This measures the effect of opting into a session, not a new default or an intrinsic advantage over C#. The earlier [serial lease comparison](../npgsql/README.md) also gave C# a persistent connection.

Every timed request checks status and all response bytes against the same independent fixture. The client uses persistent HTTP/1.1 connections and waits for each complete response before issuing another. The [load verifier](../../../../../cohesive_evals/order_details/load.py) requires unchanged backend identities and exactly one additional prepared execution per measured request across the pool. A second check requires the number of calls through the session to match. No shared results or overlapping queries on a single connection are allowed.

Concurrent studies use 64 pooled connectors per application. After preparing every connector, the client warms each treatment with 8,192 additional requests, then releases all slots for the initial counter snapshot. One 64-slot lease spans all measured batches for that host in a trial. The final snapshot follows disposal. This measures steady state and excludes acquisition and teardown. It does not measure the cost of reserving capacity in a shared service.

Each comparison has three independent trials. We rotate and reverse reader order. Absolute metrics are medians of individual batches, except GC totals summed by generation. Percentage changes use the median of ratios within matched rounds, minus one. Parentheses show wins by the first reader. Lower allocation and latency and higher throughput are better. Comparisons across separate runs on this shared machine are less reliable. The [same host and database image](../tail/README.md#method-and-environment) ran all services with .NET 10, Npgsql 10.0.3 and PostgreSQL 17.10 on Docker Desktop. Each service used a separate disposable database.

## Sustained 32 clients

Three trials ran 12 balanced rounds each with 8,192 measured requests per reader per round, for 884,736 checked responses. The leased reader improved paired throughput and p50 in all three trials. It also used about 429 fewer allocated bytes per request. The two SDK treatments still allocated more than pooled C#.

| Clients | Reader | Requests/s | p50 µs | p95 µs | p99 µs | Bytes/request | GC 0/1/2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 32 | C# | 25,333 | 1,147 | 1,846 | 3,003 | 6,582 | 13 / 7 / 2 |
| 32 | Pooled | 25,042 | 1,169 | 1,830 | 3,272 | 8,950 | 16 / 7 / 3 |
| 32 | Leased | 27,757 | 1,050 | 1,702 | 2,911 | 8,521 | 18 / 9 / 3 |

| Clients | Leased vs | Throughput | p50 | p95 | p99 | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 32 | Pooled | +12.7% (31/36) | −10.8% (33/36) | −11.6% (26/36) | −16.7% (25/36) | −4.7% (36/36) |
| 32 | C# | +8.3% (26/36) | −7.4% (31/36) | −5.8% (25/36) | −11.6% (21/36) | +29.5% (0/36) |

| Clients | Leased vs | Throughput by trial | p99 by trial |
| ---: | --- | ---: | ---: |
| 32 | Pooled | +12.5% / +12.1% / +15.6% | −18.2% / −19.4% / −14.7% |
| 32 | C# | +5.1% / +9.0% / +8.3% | −6.0% / −18.7% / −3.1% |

### Why the p99 answer depends on aggregation

Across 294,912 requests per reader, [combined p99](long/sensitivity.json) was 4.425 ms leased, 4.362 ms pooled and 3.901 ms for C#. That puts leased p99 **1.4% above pooled and 13.4% above C#**. The paired comparison above measures a typical round. Combining individual timings gives more weight to how many slow responses occurred inside a burst. The two calculations answer different questions.

| Reader | Combined p99 by trial (ms) | Requests over 10 ms | Most over 10 ms in one batch |
| --- | ---: | ---: | ---: |
| C# | 5.587 / 2.948 / 3.235 | 431 | 325 |
| Pooled | 6.663 / 3.379 / 3.355 | 449 | 109 |
| Leased | 6.434 / 2.587 / 4.004 | 527 | 336 |

The [batch counts](long/bursts.json) show 336 of 527 long leased responses in one batch. Ten milliseconds is a descriptive cutoff chosen after the run. All observations are retained. The uninstrumented results cannot identify the cause of those specific bursts. For a service-level objective over all requests, use the combined percentile.

## Mixed load

The mixed schedule checked 442,368 responses at 1, 8, 32 and 64 clients in 18 rounds per load. Each batch measured 2,048 responses. At 32 clients, the session increased throughput by 7.8% and reduced paired p99 by 9.8% against the ordinary SDK. [Combined p99](mixed/sensitivity.json) for those 36,864 requests per reader was 2.356 ms leased, 4.009 ms pooled and 4.354 ms for C#. Neither SDK reader had a [response above 10 ms](mixed/bursts.json) at 32 clients in this shorter sweep. At 64 clients the direction of the p99 change varied by trial.

| Clients | Reader | Requests/s | p50 µs | p95 µs | p99 µs | Bytes/request | GC 0/1/2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | C# | 2,755 | 323 | 556 | 760 | 6,404 | 0 / 0 / 0 |
| 1 | Pooled | 2,604 | 340 | 544 | 706 | 8,249 | 6 / 3 / 3 |
| 1 | Leased | 3,203 | 273 | 470 | 641 | 7,899 | 0 / 0 / 0 |
| 8 | C# | 11,995 | 630 | 865 | 1,096 | 6,469 | 1 / 1 / 0 |
| 8 | Pooled | 11,324 | 663 | 917 | 1,188 | 8,650 | 2 / 0 / 0 |
| 8 | Leased | 13,412 | 565 | 773 | 1,069 | 8,256 | 9 / 3 / 3 |
| 32 | C# | 26,875 | 1,088 | 1,690 | 2,188 | 6,570 | 2 / 2 / 0 |
| 32 | Pooled | 26,634 | 1,127 | 1,692 | 2,122 | 8,917 | 1 / 0 / 0 |
| 32 | Leased | 28,785 | 1,030 | 1,616 | 1,922 | 8,500 | 0 / 0 / 0 |
| 64 | C# | 37,106 | 1,557 | 2,375 | 2,941 | 6,630 | 3 / 0 / 0 |
| 64 | Pooled | 33,439 | 1,772 | 2,758 | 3,334 | 9,038 | 0 / 0 / 0 |
| 64 | Leased | 39,106 | 1,493 | 2,287 | 2,713 | 8,623 | 1 / 1 / 0 |

| Clients | Leased vs | Throughput | p50 | p95 | p99 | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Pooled | +19.9% (17/18) | −18.7% (18/18) | −16.5% (14/18) | −15.0% (11/18) | −4.2% (18/18) |
| 1 | C# | +12.6% (16/18) | −10.3% (17/18) | −14.7% (15/18) | −16.5% (14/18) | +23.4% (0/18) |
| 8 | Pooled | +15.3% (18/18) | −14.3% (18/18) | −14.6% (17/18) | −12.1% (12/18) | −4.6% (18/18) |
| 8 | C# | +10.8% (17/18) | −9.8% (18/18) | −10.6% (17/18) | −11.2% (11/18) | +27.6% (0/18) |
| 32 | Pooled | +7.8% (14/18) | −7.6% (15/18) | −5.0% (11/18) | −9.8% (13/18) | −4.7% (18/18) |
| 32 | C# | +7.1% (15/18) | −5.6% (15/18) | −4.3% (14/18) | −11.6% (12/18) | +29.4% (0/18) |
| 64 | Pooled | +13.5% (13/18) | −13.7% (15/18) | −13.5% (13/18) | −17.6% (12/18) | −4.7% (18/18) |
| 64 | C# | +5.7% (12/18) | −5.5% (13/18) | −2.2% (9/18) | −5.6% (10/18) | +29.9% (0/18) |

<details>
<summary>Throughput and p99 changes by trial</summary>

| Clients | Leased vs | Throughput by trial | p99 by trial |
| ---: | --- | ---: | ---: |
| 1 | Pooled | +22.7% / +23.6% / +11.0% | −15.0% / −20.6% / +9.8% |
| 1 | C# | +13.5% / +12.4% / +13.5% | −25.9% / −19.7% / +0.2% |
| 8 | Pooled | +18.1% / +12.6% / +16.8% | −11.3% / +8.4% / −26.7% |
| 8 | C# | +9.7% / +9.3% / +12.4% | −1.8% / −4.4% / −14.5% |
| 32 | Pooled | +12.0% / +7.2% / +7.0% | −11.9% / −7.8% / −17.6% |
| 32 | C# | +9.5% / +8.3% / +3.6% | −0.5% / −18.5% / −8.3% |
| 64 | Pooled | +19.3% / +5.1% / +16.9% | −37.7% / +37.4% / −17.8% |
| 64 | C# | +5.5% / −1.9% / +8.5% | −14.2% / +13.7% / −5.6% |

</details>

## Serial HTTP

The serial benchmark used one connection per host, 3,000 warmups and 36 rounds with 300 requests per batch. Each measured lease held one slot. The study checked 97,200 timed responses. For eight children, the leased SDK saved about 350 bytes per request and reduced paired latency by 12.0% against ordinary SDK pooling. The advantage held for both larger cases.

| Children | C# (µs) | Pooled (µs) | Leased (µs) | Leased vs Pooled | Leased vs C# | Pooled vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 324.8 | 335.1 | 292.6 | −12.0% (34/36) | −8.9% (34/36) | +3.5% (10/36) |
| 512 sequential | 707.7 | 680.3 | 635.4 | −6.2% (28/36) | −10.5% (30/36) | −4.0% (25/36) |
| 512 random hex | 729.2 | 687.7 | 667.3 | −5.1% (23/36) | −6.3% (26/36) | −2.1% (21/36) |

<details>
<summary>Latency, application CPU and allocations by trial</summary>

| Children | Leased vs Pooled | Leased vs C# | Pooled vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −13.1% / −11.8% / −9.8% | −7.9% / −8.5% / −12.2% | +4.3% / +4.2% / −2.8% |
| 512 sequential | −9.5% / −4.9% / −3.3% | −13.8% / −9.9% / −8.4% | −5.2% / −4.2% / −1.7% |
| 512 random hex | −6.2% / −5.0% / −1.4% | −7.3% / −6.3% / −5.1% | +0.5% / −3.1% / −2.7% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 322 / 310 / 327 | 394 / 382 / 413 | 6,405 / 6,405 / 6,401 |
| 8 sequential | Pooled | 344 / 321 / 334 | 417 / 400 / 413 | 8,244 / 8,252 / 8,249 |
| 8 sequential | Leased | 305 / 279 / 293 | 332 / 312 / 336 | 7,900 / 7,891 / 7,904 |
| 512 sequential | C# | 703 / 654 / 724 | 910 / 848 / 951 | 129,277 / 129,300 / 129,225 |
| 512 sequential | Pooled | 690 / 677 / 684 | 862 / 842 / 892 | 102,168 / 102,154 / 102,160 |
| 512 sequential | Leased | 623 / 619 / 664 | 756 / 723 / 787 | 101,813 / 101,828 / 101,806 |
| 512 random hex | C# | 723 / 755 / 709 | 885 / 878 / 913 | 160,638 / 160,639 / 160,624 |
| 512 random hex | Pooled | 692 / 702 / 662 | 949 / 943 / 938 | 122,796 / 122,767 / 122,775 |
| 512 random hex | Leased | 640 / 660 / 671 | 884 / 849 / 867 | 122,430 / 122,455 / 122,444 |

</details>

The [guard suite](serial/guard/checked.json) covers strict projection, transactions and limits. The [boundary suite](serial/boundaries/checked.json) checks the response size contract. Both SDK readers retained the [two-column primary-key lookup](serial/first/plans.json). These checks run separately from timed traffic.

## Evidence

| Study | Inputs and samples | Summary |
| --- | --- | --- |
| Diagnostic setup | [SDK, instrumentation and DLLs](inputs.json) · [Socket timer](TailTiming.cs.in) · [Collector](../profile_io.py) | [Previous SQL and plans](../tail/serial/first/prepared.json) |
| Server logging on | [Client samples and server durations](logged) | [Stages](logged/stages.json) · [Comparisons](logged/summary.json) |
| Server logging off | [Client samples](plain) | [Stages](plain/stages.json) · [Comparisons](plain/summary.json) |
| Serial | [SDK](serial/sdk.json) · [DLLs](serial/readers.json) · [Trials](serial) | [Measurements](serial/summary.json) |
| Sustained | [Trials](long) | [Comparisons](long/summary.json) · [Combined p99](long/sensitivity.json) |
| Mixed | [Trials](mixed) | [Comparisons](mixed/summary.json) · [Combined p99 at 32](mixed/sensitivity.json) |

Each diagnostic `stages` entry corresponds to the same index in the batch's HTTP `ticks`. The first six values are entry, setup, dispatch, socket wait, handoff and provider remainder in host ticks. Next come backend PID, ordinal, first read size, total bytes read before resumption, reads, immediate completions, async worker completions and client GC pause delta. In the logged study, each server file contains one array per PID in each reader, ordered from ordinal 1. Each item gives reset, bind and execute durations in µs, omitting reset for `noreset`.

## Reproduce

Run offline from the evaluation root.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_io.py" "$probe/io"
python3.13 -B "$probe/order/test_prepared.py"
```

For fresh runs, use the [published SDK inputs](../README.md#published-sdk-inputs) and the same exports as above. The diagnostic socket hooks require the tested Unix runtime. Keep the workspace private. It includes raw PostgreSQL logs with SQL text. Only compact durations and per-request samples belong in the archive.

```sh
docker pull postgres:17.10-alpine3.24
work="$(mktemp -d)"
python3.13 -B "$probe/profile_io.py" "$work/timing" --sdk "$COHESIVE_SDK"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --parallel
python3.13 -B "$probe/profile_io.py" "$work/run" --prepared "$work/serial"
```

The diagnostic build manifest is in `timing/diag/inputs.json`. The two diagnostic results are under `timing/{logged,plain}/concurrent`. The uninstrumented results are under `serial/results` and `run/{long,mixed}/concurrent`.
