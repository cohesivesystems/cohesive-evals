# Order Details latency bursts at 32 clients

**Limiting database concurrency did not reliably improve p99.** Most extreme waits coincided with stalls on two independent idle databases. In the uninstrumented 32-client rerun, combined p99 was 2.506 ms for the unrestricted lease, 2.518 ms with 24 slots and 2.489 ms with 16. The two limits cost 6.4% and 23.3% of paired throughput respectively.

Keep the [existing parallel lease](../io/README.md) for this workload. The new [opt-in queue](https://github.com/cohesivesystems/cohesive/commit/a4818ccf6653b967c600a9fcd5bf0a18ae036994) lets callers reserve fewer connections. The measurements support using it when a connection budget is required. They do not justify enabling it to improve latency.

The [Linux follow-up](../linux/README.md) compares direct connections inside the Docker VM with the same Linux applications using published host ports and a fresh Mac run.

## What caused the bursts

The [previous sustained comparison](../io/README.md#why-the-p99-answer-depends-on-aggregation) had 527 leased responses over 10 ms. All occurred in the first trial. One batch accounted for 336 and the immediately following C# batch had 325. Those samples have no request-level breakdown, so they cannot prove the cause of that historical incident.

We repeated the workload on [7319d238](https://github.com/cohesivesystems/cohesive/commit/7319d23869a4feb7fe058b4ba6a6c6a76c3b6059) using three separate applications and three disposable PostgreSQL instances on the same Docker Desktop VM. While one application served 32 HTTP clients, **all three** ran a synchronous prepared `SELECT 1` every two milliseconds plus query time. Each used a dedicated thread, a separate unpooled connector and no application query or worker-pool dispatch. Only one database received Order Details traffic. The other two were idle apart from these probes.

The [client](client.patch) recorded request start offsets and server timing intervals on a shared monotonic host clock. A signal counted as slow when its query took at least 2 ms without a recorded process GC pause. We required at least 1 ms of simultaneous overlap between the application's `ExecuteReaderAsync` wait and slow probes on **both** idle databases. We then shifted the joint signal by half the batch duration with wraparound and repeated the test on the same reader intervals. This estimates how often long waits would overlap the signals by coincidence. The thresholds are diagnostic choices.

### Where the time went

Three trials checked 884,736 responses. Each reader had 36 batches of 8,192 requests. A burst here is a group of overlapping HTTP requests over 10 ms within one batch. A lone request also counts as one group. Requests within a group are correlated. The table uses absolute counts and mean durations **among those requests**, not component percentiles.

| Diagnostic reader | Over 10 ms | Groups | HTTP mean | Reader wait | Both idle | Shifted | Both idle with no client or server GC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C# pooled | 262 | 11 | 20.58 ms | 20.04 ms | 230 | 1 | 229 |
| SDK leased | 360 | 14 | 13.71 ms | 12.77 ms | 327 | 0 | 252 |
| SDK leased, 16-request control | 19 | 2 | 13.38 ms | 6.47 ms | 16 | 0 | 16 |

In **13 of 14** leased groups, at least one slow request coincided with the two idle databases. The largest contiguous shared interval averaged 8.26 ms across all 360 long requests, including zero when no interval overlapped. The active database's separate probe overlapped 299 of them. On 64 requests the service recorded at least 1 ms of GC pause. On 12 the client did. GC can contribute, but 252 requests showed simultaneous idle delays with no recorded client or service pause.

This localizes most extreme waits to stalls shared across independent PostgreSQL connections. A query plan, lock on the Order Details table or a continuation delayed only in the active application cannot explain synchronous waits against the other two databases. Host scheduling, Docker forwarding and the VM are shared. This test cannot distinguish them. The [prior socket profile](../io/README.md) measured PostgreSQL execution and worker handoffs separately.

The extreme stalls explain only part of p99. Of the 2,950 leased responses at or above the combined p99, 1,448 overlapped both idle probes, versus 58 after the shift. The rest cannot all be assigned to the same cause. [Timing summary and per-trial groups](profile/stages.json) · [Per-request samples](profile)

### Admission control experiment

The diagnostic intervention capped the entire application request after timing entry at 16 concurrent handlers. The client kept 32 requests outstanding. The other leased host used the same binaries with no cap. Waiting counted toward latency. Responses over 10 ms fell from 360 to 19 and combined p99 went from 3.261 to 3.209 ms. Median paired p99 **rose 5.6%**, p50 rose 34.5% and throughput fell 23.0%. These runs were rotated, so each treatment encountered different external stalls. The small number of groups makes the extreme-count reduction particularly uncertain.

This control motivated testing a narrower limit around the database operation with the timing hooks removed. It did not justify a default limit.

## SDK change

[Commit a4818ccf](https://github.com/cohesivesystems/cohesive/commit/a4818ccf6653b967c600a9fcd5bf0a18ae036994) adds `OpenQueuedKeyedWebJsonSessionAsync`. A caller can bound the connections in use and the number of extra reads waiting for one. For example, for a trusted operation with up to 32 callers and a budget of 16 connections, an application can use

```csharp
await using var session = await details.OpenQueuedKeyedWebJsonSessionAsync(
    concurrency: 16, maxQueuedReads: 16,
    omitRepeatedFields: false, inferPresence: true, cancellationToken: token);
var results = await Task.WhenAll(orderIds.Select(id => session.ReadAsync(id, token)));
```

The first 16 reads can run independently. Up to 16 more can wait. The 33rd outstanding call fails immediately. The caller's cancellation token covers waiting and execution. Each admitted read executes its own SQL statement after obtaining a slot. Finishing or failing a read returns the slot. Cancelling a waiter does not consume one. Finish outstanding calls before disposing. Connections retain session state until disposal, so use a single trust boundary and reserve pool capacity for other work.

Existing parallel sessions still reject excess calls immediately. The new option controls how many operations can be exposed to a shared stall at once. It cannot shorten a VM pause, and queued callers can also experience the delay.

## Uninstrumented native comparison

All SDK hosts used [identical binaries](serial/readers.json) at `a4818ccf` and the same prepared SQL. Only the policy selected by [the service fixture](queued.patch) changed. The base data source supported 64 connectors per application. We chose an intermediate limit of 24 after the diagnostic intervention and before the final runs to test the throughput tradeoff.

| Reader | Reserved connections | Extra waiting calls | Raw label |
| --- | ---: | ---: | --- |
| Conventional C# with ordinary pooling | 0 | Provider pool policy | `conventional` |
| Parallel lease | 64 | 0 | `leased` |
| Intermediate limit | 24 | 40 | `queued24` |
| Diagnostic limit applied inside the SDK | 16 | 48 | `queued` |

All time waiting for admission is included in HTTP latency. The [load client](../allocation/Client/Program.cs) prepares the entire pool, warms each treatment with another 8,192 requests and takes counter snapshots before and after timing. Lease acquisition and disposal are outside timed batches. The [verifier](../../../../../cohesive_evals/order_details/load.py) checks complete responses, service and backend identities, session calls, prepared counts, guard evidence and matched schedules. Every accepted request must produce one prepared execution. No calls are retried or dropped.

The **primary measure** is nearest-rank p99 across all individual responses at 32 clients per reader, with equal counts across trials. We also report counts over 10 ms using the [previous threshold](../io/long/bursts.json), and medians of ratios within each matched round. Positive throughput and negative latency or allocation changes are improvements. Parentheses show wins by the constrained reader against Leased. Absolute metrics are medians of batches apart from total GC counts by generation. The combined and paired measures weight bursts differently. The client is closed-loop and cannot establish behavior under a fixed arrival rate.

Each reader ran against a separate PostgreSQL instance with the same 35,805 shuffled reservations, 4,102 orders and plain order ID index. The [same shared host and pinned PostgreSQL image](../tail/README.md#method-and-environment) were used with .NET 10, Npgsql 10.0.3 and PostgreSQL 17.10. Reader order rotates and reverses. No observations were removed.

## Sustained 32 clients

Three trials of 16 balanced rounds measured 8,192 requests per reader per round. We checked 393,216 responses per reader and 1,572,864 overall. The [prepared counters](long/usage.json) confirmed each trial used 32 distinct connections for the unrestricted lease and 24 and 16 for the limited sessions.

| 32-client p99 (ms) | Reader | vs Leased | p99 (ms) by trial | Over 10 ms | Over 10 ms by trial |
| ---: | --- | ---: | ---: | ---: | ---: |
| 2.688 | C# | +7.3% | 2.543 / 2.800 / 2.653 | 162 | 35 / 63 / 64 |
| 2.506 | Leased | — | 2.147 / 2.393 / 3.132 | 117 | 0 / 1 / 116 |
| 2.518 | 24 slots | +0.5% | 2.256 / 2.363 / 3.092 | 79 | 0 / 0 / 79 |
| 2.489 | 16 slots | −0.7% | 2.279 / 2.804 / 2.405 | 112 | 0 / 112 / 0 |

Moving from 32 active connections to 16 reduced combined p99 by just 17 µs. The direction varied by trial. All 112 responses over 10 ms at 16 slots came from the second trial. Of 117 on the unrestricted lease, 116 came from the third. The 24-slot run had 79 and all came from one trial. There is no stable ordering of the extreme counts.

| Clients | Reader | Requests/s | p50 µs | p95 µs | p99 µs | Bytes/request | GC 0/1/2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 32 | C# | 26,615 | 1,116 | 1,755 | 2,430 | 6,568 | 15 / 6 / 1 |
| 32 | Leased | 28,533 | 1,044 | 1,650 | 2,271 | 8,509 | 22 / 7 / 3 |
| 32 | 24 slots | 26,677 | 1,136 | 1,723 | 2,248 | 8,526 | 21 / 6 / 3 |
| 32 | 16 slots | 21,883 | 1,417 | 1,895 | 2,352 | 8,560 | 21 / 6 / 3 |

| Clients | vs Leased | Throughput | p50 | p95 | p99 | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 32 | 24 slots | −6.4% (3/48) | +8.5% (2/48) | +5.2% (8/48) | +0.6% (23/48) | +0.2% (12/48) |
| 32 | 16 slots | −23.3% (2/48) | +35.7% (1/48) | +14.5% (2/48) | +3.5% (22/48) | +0.6% (2/48) |

| Clients | vs Leased | Throughput by trial | p99 by trial |
| ---: | --- | ---: | ---: |
| 32 | 24 slots | −7.1% / −5.7% / −6.9% | +3.5% / −1.0% / −1.2% |
| 32 | 16 slots | −23.4% / −22.7% / −23.4% | +3.5% / +10.2% / −1.9% |

The 16-slot limit increased p50 by 35.7% and p95 by 14.5%. The 24-slot limit cost less throughput but still increased both percentiles. The limits lost throughput in every trial. Paired p99 changed by +3.5% and +0.6% for 16 and 24 slots, respectively. A better result in one aggregate or one batch is insufficient to conclude the bursts are fixed.

## Mixed load

Three trials ran eight rounds per load with 2,048 requests per batch for 786,432 checked responses. None of the SDK hosts had a response over 10 ms in the 32-client batches. The [counter deltas](mixed/usage.json) show 64, 24 and 16 distinct connections used by the three SDK policies across all loads in each trial.

| 32-client p99 (ms) | Reader | vs Leased | p99 (ms) by trial | Over 10 ms | Over 10 ms by trial |
| ---: | --- | ---: | ---: | ---: | ---: |
| 2.643 | C# | +17.7% | 2.863 / 3.002 / 2.364 | 32 | 0 / 32 / 0 |
| 2.244 | Leased | — | 2.246 / 2.164 / 2.293 | 0 | 0 / 0 / 0 |
| 2.337 | 24 slots | +4.1% | 2.471 / 2.252 / 2.146 | 0 | 0 / 0 / 0 |
| 2.209 | 16 slots | −1.6% | 2.103 / 2.417 / 2.208 | 0 | 0 / 0 / 0 |

At 32 clients, the 16-slot limit reduced combined p99 by 1.6% but reduced throughput by 22.5%. At 64 clients, paired p99 increased 21.1% with 24 slots and 42.0% with 16. Neither policy won a single 64-client throughput comparison.

| Clients | vs Leased | Throughput | p50 | p95 | p99 | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 24 slots | +2.3% (19/24) | −2.9% (21/24) | −2.8% (16/24) | −0.3% (13/24) | ≈0.0% (13/24) |
| 1 | 16 slots | +3.8% (18/24) | −3.1% (18/24) | −5.9% (16/24) | −5.4% (14/24) | ≈0.0% (14/24) |
| 8 | 24 slots | +0.7% (13/24) | −0.1% (13/24) | −0.6% (13/24) | −1.2% (13/24) | −0.1% (17/24) |
| 8 | 16 slots | +0.4% (13/24) | −0.2% (13/24) | −0.5% (15/24) | −0.4% (12/24) | ≈0.0% (15/24) |
| 32 | 24 slots | −5.9% (5/24) | +8.0% (1/24) | +6.2% (7/24) | −1.8% (14/24) | +0.2% (9/24) |
| 32 | 16 slots | −22.5% (0/24) | +35.0% (0/24) | +13.9% (3/24) | +5.3% (9/24) | +0.6% (1/24) |
| 64 | 24 slots | −33.5% (0/24) | +52.9% (0/24) | +35.6% (2/24) | +21.1% (4/24) | −0.4% (21/24) |
| 64 | 16 slots | −45.7% (0/24) | +94.9% (0/24) | +55.7% (2/24) | +42.0% (4/24) | −0.7% (24/24) |

<details>
<summary>Absolute results, GC counts and trial variation</summary>

| Clients | Reader | Requests/s | p50 µs | p95 µs | p99 µs | Bytes/request | GC 0/1/2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | C# | 3,155 | 301 | 397 | 545 | 6,401 | 1 / 1 / 1 |
| 1 | Leased | 3,566 | 269 | 339 | 406 | 7,917 | 0 / 0 / 0 |
| 1 | 24 slots | 3,674 | 262 | 331 | 410 | 7,916 | 2 / 1 / 1 |
| 1 | 16 slots | 3,698 | 261 | 333 | 413 | 7,915 | 0 / 0 / 0 |
| 8 | C# | 12,431 | 627 | 824 | 942 | 6,467 | 2 / 2 / 1 |
| 8 | Leased | 13,693 | 557 | 735 | 957 | 8,274 | 9 / 3 / 3 |
| 8 | 24 slots | 13,947 | 559 | 734 | 831 | 8,269 | 6 / 2 / 2 |
| 8 | 16 slots | 13,777 | 562 | 733 | 867 | 8,280 | 9 / 3 / 3 |
| 32 | C# | 26,419 | 1,120 | 1,756 | 2,648 | 6,568 | 4 / 3 / 0 |
| 32 | Leased | 28,489 | 1,034 | 1,621 | 2,004 | 8,511 | 0 / 0 / 0 |
| 32 | 24 slots | 26,684 | 1,126 | 1,705 | 2,032 | 8,522 | 2 / 1 / 0 |
| 32 | 16 slots | 22,085 | 1,401 | 1,865 | 2,101 | 8,562 | 0 / 0 / 0 |
| 64 | C# | 37,783 | 1,563 | 2,370 | 2,706 | 6,618 | 2 / 0 / 0 |
| 64 | Leased | 40,232 | 1,460 | 2,232 | 2,796 | 8,634 | 1 / 1 / 0 |
| 64 | 24 slots | 26,725 | 2,262 | 2,976 | 3,434 | 8,599 | 0 / 0 / 0 |
| 64 | 16 slots | 22,057 | 2,845 | 3,415 | 3,702 | 8,571 | 2 / 2 / 0 |

| Clients | vs Leased | Throughput by trial | p99 by trial |
| ---: | --- | ---: | ---: |
| 1 | 24 slots | +0.8% / +4.6% / +2.8% | +13.4% / −20.5% / −2.4% |
| 1 | 16 slots | +4.1% / +6.0% / +1.3% | +1.1% / −16.5% / −6.1% |
| 8 | 24 slots | +1.1% / +0.2% / +1.6% | −7.0% / +2.5% / −2.8% |
| 8 | 16 slots | −0.4% / +1.2% / −0.2% | −6.2% / −1.3% / +0.2% |
| 32 | 24 slots | −5.6% / −6.9% / −5.8% | +1.0% / −1.1% / −5.3% |
| 32 | 16 slots | −21.6% / −22.2% / −22.7% | +6.8% / +10.5% / +1.4% |
| 64 | 24 slots | −33.9% / −28.9% / −34.3% | +39.1% / +14.2% / +26.1% |
| 64 | 16 slots | −46.6% / −42.2% / −46.8% | +52.3% / +18.9% / +47.2% |

</details>

## Serial correctness control

The serial suite checked 97,200 responses with one client and one pool slot per host. Both SDK treatments resolve to a single lease with no extra waiters, so small differences here measure run variability. Each trial used 3,000 warmups and 12 balanced rounds of 300 calls per reader and key.

| Children | C# (µs) | Leased (µs) | Queued (µs) | Queued vs Leased | Queued vs C# | Leased vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 308.7 | 289.8 | 286.6 | −0.2% (19/36) | −7.6% (36/36) | −6.6% (33/36) |
| 512 sequential | 629.2 | 590.5 | 596.4 | +1.7% (12/36) | −7.8% (32/36) | −9.2% (34/36) |
| 512 random hex | 682.5 | 623.3 | 623.7 | +1.7% (16/36) | −7.8% (34/36) | −8.0% (32/36) |

<details>
<summary>Per-trial latency, CPU and allocations</summary>

| Children | Queued vs Leased | Queued vs C# | Leased vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | ≈0.0% / +0.7% / −2.6% | −9.3% / −8.1% / −6.3% | −8.1% / −6.5% / −5.4% |
| 512 sequential | +4.4% / +0.4% / +1.6% | −4.9% / −9.4% / −8.9% | −9.0% / −8.1% / −11.7% |
| 512 random hex | +2.8% / +1.7% / +0.3% | −8.8% / −9.6% / −5.9% | −6.4% / −11.6% / −6.6% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 324 / 302 / 306 | 397 / 347 / 404 | 6,415 / 6,404 / 6,408 |
| 8 sequential | Leased | 293 / 278 / 291 | 334 / 296 / 330 | 7,913 / 7,913 / 7,914 |
| 8 sequential | Queued | 301 / 278 / 288 | 322 / 287 / 327 | 7,922 / 7,917 / 7,923 |
| 512 sequential | C# | 699 / 627 / 624 | 890 / 862 / 857 | 129,273 / 129,251 / 129,282 |
| 512 sequential | Leased | 618 / 570 / 568 | 765 / 702 / 697 | 101,845 / 101,864 / 101,882 |
| 512 sequential | Queued | 663 / 583 / 572 | 751 / 701 / 707 | 101,836 / 101,859 / 101,873 |
| 512 random hex | C# | 719 / 674 / 655 | 878 / 833 / 856 | 160,629 / 160,647 / 160,666 |
| 512 random hex | Leased | 644 / 602 / 614 | 788 / 785 / 779 | 122,485 / 122,506 / 122,511 |
| 512 random hex | Queued | 657 / 624 / 603 | 817 / 810 / 786 | 122,492 / 122,489 / 122,531 |

</details>

The [projection, limit and transaction guards](serial/guard/checked.json) and [response boundary checks](serial/boundaries/checked.json) run outside measurement. Both SDK readers retained the [two-column order lookup](serial/first/plans.json).

## Evidence

| Study | Raw inputs | Verification and results |
| --- | --- | --- |
| Independent database probes | [Manifest](profile/inputs.json) · [Trials](profile) | [Overlapping signals](profile/stages.json) · [Control](profile/summary.json) |
| Serial | [SDK pins](serial/sdk.json) · [Trials](serial) | [Summary](serial/summary.json) |
| Sustained 32 | [Trials](long) · [Combined p99](long/sensitivity.json) · [Long waits](long/bursts.json) | [16 slots](long/summary.json) · [24 slots](long/intermediate.json) |
| Mixed | [Trials](mixed) · [Combined p99](mixed/sensitivity.json) · [Long waits](mixed/bursts.json) | [16 slots](mixed/summary.json) · [24 slots](mixed/intermediate.json) |

In the diagnostic archive, `ticks` and `stages` use the same request index. The stage vector holds six intervals in host ticks (entry, setup, dispatch, reader wait, rows, finish), pending items, worker count, thread-change and synchronous-completion flags, server pause delta, sampled worker delay, client pause delta and the request start relative to the batch origin. Delivery is the remaining part of HTTP time. Each `signals` array holds query start and end relative to that same origin and a process pause delta. GC deltas use 100 ns units. Query intervals can cross a batch boundary. [Client changes](client.patch) · [Host changes](pulse.patch) · [Replay](../profile_bursts.py)

## Reproduce

From the evaluation root, use Python 3.13 for offline replay.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_bursts.py" "$probe/burst"
python3.13 -B "$probe/order/test_prepared.py"
```

For fresh runs, set `COHESIVE_SDK` as in [published SDK inputs](../README.md#published-sdk-inputs), then use the same exports as above.

```sh
docker pull postgres:17.10-alpine3.24
work="$(mktemp -d)"
python3.13 -B "$probe/profile_bursts.py" "$work/diagnostic" --sdk "$COHESIVE_SDK"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --queued
python3.13 -B "$probe/profile_bursts.py" "$work/run" --prepared "$work/serial"
```

Outputs are under `diagnostic/profile/concurrent`, `serial/results`, `run/long/concurrent` and `run/mixed/concurrent`. The archive includes the JSON files from these folders, including compressed timing samples, and excludes temporary applications, logs and container data.
