# Checkpoint reuse across concurrent shipping orders

**A shared adapter repeatedly loses the previous order’s verified checkpoint when workers interleave.** With eight workers, giving each worker its own adapter reduced paired checkpoint load time by **32.5%** and increased paired throughput by **37.8%**. The control uses the existing SDK. The single-worker latency result was flat.

## Why loads slow down under concurrency

The [PostgreSQL paging code](https://github.com/cohesivesystems/cohesive/blob/437068088118b4c3eb0520599f6725747f351ff6/src/adapters/Cohesive.Adapters.Postgres/PostgresProcessDurableStorePaging.cs#L49-L138) keeps a weak reference to **one** verified aggregate per adapter. The next operation can reuse that aggregate if the bytes match. When the new version retains earlier commit receipts, the decoder can reuse those verified snapshots. If another order replaces the entry, the next load generally has to deserialize and re-encode the full history.

In the [shared profile](profiles/baseline/first.json.gz), another order occupied that slot on **2,622 of 2,952 loads** at eight lanes, up from 70 at one lane. The [control](profiles/candidate/first.json.gz) creates an adapter for each worker lane before the batch starts. The workers still share a connection pool, database, authority, HTTP client and compiled plan. At eight lanes this reduced mismatched entries to **39** and brought mean load time per order down **31.8%**, from 279.7 to 190.8 ms.

| Lanes | Adapter | Exact reuse | Reused receipt history | Other order | No live entry | Mean load time per order |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Shared | 1,282 | 1,470 | 70 | 130 | 85.6 ms |
| 1 | Per lane | 1,278 | 1,468 | 68 | 138 | 88.3 ms |
| 4 | Shared | 615 | 157 | 2,075 | 105 | 190.1 ms |
| 4 | Per lane | 1,155 | 1,238 | 53 | 506 | 126.1 ms |
| 8 | Shared | 209 | 19 | 2,622 | 102 | 279.7 ms |
| 8 | Per lane | 1,057 | 967 | 39 | 889 | 190.8 ms |

Each row covers 72 orders and 2,952 standalone loads. A lane handles several orders in sequence, so even a private adapter can still see the prior order. A weak reference may also lose its target between calls. The trace reports whether a target was available, without inferring a specific collection.

### Time inside standalone loads

| Mean cumulative time per order | Shared, 1 lane | Shared, 4 lanes | Shared, 8 lanes | Per lane, 8 lanes |
| --- | ---: | ---: | ---: | ---: |
| Read root | 6.7 ms | 9.4 ms | 13.9 ms | 13.2 ms |
| Fetch pages | 20.3 ms | 25.5 ms | 37.6 ms | 35.4 ms |
| Verify pages and aggregate | 11.6 ms | 14.0 ms | 18.2 ms | 20.0 ms |
| Identify reusable receipt history on successful reuse | 11.1 ms | 0.6 ms | 0.03 ms | 8.6 ms |
| Decode JSON including failed reuse attempts | 13.0 ms | 60.9 ms | 86.8 ms | 40.7 ms |
| Re-encode, check canonical bytes and finish reconstruction | 13.4 ms | 66.1 ms | 93.6 ms | 47.7 ms |

These are selected intervals. [Full phase totals](summary.json) include transaction setup, materialization, reference store restoration, the provider clock, operation and completion. With one shared adapter, decoding and canonical validation contributed **154.0 ms of the 194.1 ms** increase from one to eight lanes. Successful history scanning fell by 11.1 ms over the same range. Root and page fetches together increased by 24.4 ms. These are elapsed times including scheduling, not CPU samples.

The [SDK overlay](phases.patch) records successive intervals using a separate clock per asynchronous load. The [worker overlay](clock.patch) attaches the measurements to their enclosing calls. Only standalone `LoadAsync` calls contribute here. Changing adapter placement also affects reads inside commits, acquisitions and renewals, so the whole-order gain cannot be assigned exclusively to standalone loads. Both profiles read and validate the current pages, enforce the same byte limits, and preserve canonical verification, transaction boundaries and evidence.

## Native comparison

[SDK 43706808](https://github.com/cohesivesystems/cohesive/commit/437068088118b4c3eb0520599f6725747f351ff6) is the merge of #1205. The [shared driver](../parallel.patch) and [per-lane control](lane.patch) use the same SDK sources, PostgreSQL 17.10, server GC, shipping model and recovery policy. Only the control constructs a separate adapter per lane before opening the start gate. Each adapter lasts for its batch. Construction time is outside the timed interval. Both sides use the same authority on one database per trial. No SDK code or durability settings changed in these timing runs.

Each of three trial pairs ran the same rotating 1, 4 and 8 lane schedule in fresh processes and databases. The launch order was shared then per lane, per lane then shared, shared then per lane. Each batch completed 24 independent orders with equal numbers of clean payments, lost replies and retries. The tables use the raw [shared](baseline/inputs.json) and [per-lane](candidate/inputs.json) archives. The instrumented profiles above ran separately.

| Lanes | Median load time per order | Median whole order | Orders/s | Observed order p99 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 89.9 → 83.7 ms | 377 → 356 ms | 2.28 → 2.44 | 2,012 → 1,208 ms |
| 4 | 194.6 → 121.5 ms | 651 → 464 ms | 5.26 → 7.09 | 2,834 → 2,184 ms |
| 8 | 287.5 → 191.8 ms | 972 → 648 ms | 7.43 → 11.15 | 2,574 → 1,060 ms |

Times above pool 216 timed orders per placement and width. Orders/s divides completed orders by summed batch wall time. For the comparisons below, each round is paired by trial and rotation. We take the median ratio of corresponding batch medians for latency and the median ratio of rates for throughput, so percentages differ from ratios of the pooled figures.

| Lanes | Change in load time | Change in order latency | Change in throughput | Faster batches by throughput |
| ---: | ---: | ---: | ---: | ---: |
| 1 | −2.0% | +0.1% | +8.2% | 8/9 |
| 4 | −34.5% | −24.4% | +35.7% | 8/9 |
| 8 | −32.5% | −29.0% | +37.8% | 9/9 |

At eight lanes, median HTTP time was 44.5 ms on both sides. Median cumulative store time fell from 907 to 584 ms. Loads improved in every matched round at four and eight lanes. At one lane, whole-order latency was essentially flat and only four of nine batch medians improved. The one-lane throughput difference shows the effect of between-run variation, including long calls.

As a sensitivity check, divide the per-lane to shared rate ratio at eight lanes by the same ratio at one lane within each matched round. The median of those nine adjusted ratios is **1.374**, with all nine above one. This checks whether a generally faster run explains the advantage. The widths ran sequentially, so it cannot eliminate changes in host activity within a round.

### Sensitivity to slow calls

| Eight-lane trial pair | Shared orders/s | Per-lane orders/s | Orders with any store call ≥50 ms, shared → per lane |
| --- | ---: | ---: | ---: |
| First | 7.46 | 11.64 | 0 → 0 |
| Second | 6.57 | 10.22 | 29 → 14 |
| Third | 8.53 | 11.71 | 0 → 0 |

The third pair had no such calls at any width. In that pair one lane completed 2.83 → 2.85 orders/s and eight lanes still gained about 37%. The second pair had long calls on both placements. All qualifying samples remain in the comparison. The observed p99 is the third slowest of 216 orders in each cell, so individual delays can move it substantially. There are only three independent pairs. No WAL instrumentation was present to attribute individual stalls.

## Evidence and replay

Across two profiles and six uninstrumented trials the fixture verified **1,728 timed orders**, 312 warmups and eight worker restarts after payment. Each order still checks service attempts, idempotency keys, three distinct effects, four model-bound activations, three consumed replies and terminal evidence. Warmups and restarts also check terminal replay. The [concurrent shipping contract](../README.md#execution-and-replay) verifies timing bounds and actual lane overlap. The [three excluded attempts](candidate/excluded.json) exceeded the physical CPU limit during the second per-lane trial. Their raw histories and hashes are checked separately. An additional preflight timed out before timing began and produced no samples.

From the eval repository root with Python 3.13, run the following commands.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_parallel "$probe" --loads
python3 -m unittest tests.test_order_placement -k order_recovery
```

For fresh collection, follow the [dedicated VM instructions](../../../order-placement/README.md) and append `--sdk /path/to/cohesive --work /new/scratch/shipping-loads` to the module command. Use a checkout containing the pinned SDK commit.

The next SDK experiment should isolate reuse by process instance with a bounded retention policy. It must keep page verification, exact byte comparison, immutable receipt history and a full canonical decode on misses. This benchmark measures independent orders and does not establish safety for concurrent ownership of the same process or quantify memory retention.
