# Concurrent PostgreSQL shipping orders

[Bounded checkpoint reuse](cache/README.md) increased paired throughput by 28.7% at four lanes and 32.7% at eight with one shared PostgreSQL adapter. One-lane throughput fell 3.5% across two sweeps.

[Checkpoint profiling](loads/README.md) found the shared adapter's one-entry history was usually occupied by another order at eight lanes. Keeping one adapter per lane on the same connection pool reduced paired load time by 32.5% and improved paired throughput by 37.8% on the merged SDK.

Eight concurrent orders delivered **3.11×** the throughput of one in the paired comparison. Median order latency rose from **350 to 879 ms**. Most of that increase was inside the durable store. Time spent waiting on the three simulated services and any payment recovery stayed close to 44 ms.

## Equal work at each concurrency

Each worker lane processes one order at a time. We measured nine batches of 24 orders at each width using [SDK 0a0bec7f](https://github.com/cohesivesystems/cohesive/commit/0a0bec7fae55dc0a8be1f3de50ed4a5bca2db81d). Every batch has eight clean payments, eight payments with a lost reply and eight requiring a retry. All 648 timed orders are included.

| Worker lanes | Mean orders in flight | Orders/s | Paired throughput vs one | Median order | Observed p99 | Maximum |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1.00 | 2.50 | 1.00× | 350 ms | 1,275 ms | 1,751 ms |
| 4 | 3.96 | 5.63 | 2.24× | 595 ms | 2,430 ms | 2,634 ms |
| 8 | 7.89 | 8.36 | 3.11× | 879 ms | 1,358 ms | 1,368 ms |

Orders/s divides 216 completions by total batch wall time at each width. Paired throughput uses the median of the nine ratios at the same trial and round, so it differs from the ratio of pooled rates. Both parallel widths beat one lane in all nine rounds. Each batch starts all lanes together and ends when the last finishes, including dispatch, receipt construction, checks and drain. Individual latency covers the first runtime call through terminal completion, including resumes. Mean orders in flight divides summed individual latencies by batch wall time.

## Where latency grew

| Median per order | 1 lane | 4 lanes | 8 lanes |
| --- | ---: | ---: | ---: |
| Clean | 287 ms | 502 ms | 758 ms |
| Applied, reply lost | 333 ms | 576 ms | 852 ms |
| Absent, retried | 438 ms | 802 ms | 1,149 ms |
| HTTP across all scenarios | 44 ms | 43 ms | 45 ms |
| Store across all scenarios | 289 ms | 541 ms | 813 ms |
| ↳ Loads | 82 ms | 179 ms | 274 ms |
| ↳ Commits | 119 ms | 191 ms | 270 ms |
| ↳ Lease renewals | 64 ms | 115 ms | 174 ms |
| ↳ Worker acquisition | 20 ms | 55 ms | 101 ms |

Each method total sums the calls within an order before taking the median. These medians need not add up. Loads had the largest absolute increase, about **192 ms**. These inclusive method times cover SDK work, database access and scheduling. They cannot tell us which of those components limits scaling.

## Why the four-lane p99 is high

| Trial | One lane, orders/s | Four lanes, orders/s | Eight lanes, orders/s | Orders with a store call ≥50 ms at 1 / 4 / 8 lanes |
| --- | ---: | ---: | ---: | ---: |
| [First](first.json.gz) | 1.99 | 4.45 | 7.71 | 17 / 24 / 11 |
| [Second](second.json.gz) | 2.87 | 6.46 | 8.69 | 0 / 0 / 0 |
| [Third](third.json.gz) | 2.86 | 6.49 | 8.75 | 0 / 0 / 1 |

The four longest four-lane orders were all the fifth order on their respective lanes in the same batch of the first trial. Three commits and one renewal took 1.69–1.74 seconds each. The maximum four-lane order took 851 ms and 831 ms in the next two trials. All trials passed the physical CPU checks and none was discarded. This run collected no WAL counters, so we cannot attribute these calls to the [previously observed storage wait](../storage/stalls/README.md).

The observed nearest-rank p99 is the third slowest of only 216 orders per width. The pattern is too sensitive to one batch to conclude that eight lanes improve tail latency over four. This closed-loop sweep measures independent orders in one process. It does not establish saturation, competing ownership of one order or production service levels.

## Execution and replay

The [worker changes](parallel.patch) apply to the [existing fixture](../matrix). Lanes share the compiled plan, PostgreSQL provider, connection pool and HTTP client. Each has its own worker identity, runtime, operation context, HTTP clock and store wrapper. The process-wide allocation counters from the serial harness cannot be attributed to overlapping work and were removed at **all** widths. Compare against the one-lane control here.

Each trial starts a fresh PostgreSQL 17.10 database in the dedicated Linux guest. The worker and database have disjoint eight-CPU sets. The width order rotates across rounds and trials. Each lane first warms up on all three payment outcomes and replays terminal orders. Each trial also crashes a worker after payment and resumes in another process. The [recovery contract](../README.md#correctness-and-restart) checks all service attempts, three effects, four model-bound activations, three consumed replies and terminal evidence. The offline replay checks 648 timed orders, 117 warmups and three restarts, including lane overlap, ordering and timing bounds.

Recompute the [summary](summary.json) from the [pinned inputs](inputs.json) with Python 3.13 at the eval repository root.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_parallel "$probe"
python3 -m unittest tests.test_order_placement -k order_recovery_parallel
```

For a fresh run, follow the [dedicated VM setup](../../order-placement/README.md) and append `--sdk /path/to/cohesive --work /new/scratch/shipping` to the module command. The SDK checkout must contain the pinned commit.
