# Native order placement

## Sustained mixed traffic with foreach and fixed processes

**At 20,000 calls/s both processes kept pace in all eight databases.** Order p99 was about 6 ms for either process, with four wins apiece. The repeatable cost of `foreach` was allocation, up 5.3% per mixed call. At 32,000 offered calls/s both fell behind. The variable process completed 1.3% fewer calls/s in the middle of the window and accumulated a larger queue.

| Offered calls/s | Process | Completed calls/s | All calls p99 | Order p99 | Read p99 | Bytes/call | Client CPU µs/call |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 20,000 | Fixed | 19,999 | 3.98 ms | 6.05 ms | 2.81 ms | 6,904 | 139.1 |
| 20,000 | Foreach | 20,000 | 3.99 ms | 6.01 ms | 2.69 ms | 7,283 | 139.3 |
| 32,000 | Fixed | 27,272 | 2.666 s | 2.668 s | 2.666 s | 7,506 | 177.2 |
| 32,000 | Foreach | 26,986 | 2.788 s | 2.789 s | 2.788 s | 7,895 | 179.0 |

The table reports medians for each implementation. The [paired results](width/foreach/mixed/validated/summary.json) take the median of eight within-database ratios, so percentages can differ from dividing the table values. All p99s start at the original deadline and include delayed launches. Order p99 includes placements and stockouts. The mixed p99 ranks all individual calls together.

- **20,000 offered.** Paired throughput changed by less than 0.01%, mixed p99 by −1.0% and order p99 by +0.1%. Order p99 varied from 5.61 to 9.03 ms for fixed processes and 5.68 to 9.63 ms for `foreach`. The paired change at each of 2, 5, 10 and 15 items was within 0.6%. This rate caps the comparison at the offered load.
- **32,000 offered.** Neither kept pace in any trial. Foreach throughput was lower in all eight pairs. With the final drain included the paired difference was −0.85%. Both mixed and order p99 increased 5.8% in the paired comparison, with seven increases in eight databases. The median unfinished queue at the last deadline was 69,812 fixed and 74,418 variable. Order launch delay alone reached 2.22 and 2.46 seconds at p99. These are overload results for a 16-second offer. They do not establish a sustainable maximum or a per-order execution penalty of that magnitude.
- **Allocations.** Foreach used more bytes in all 16 pairs, a paired median increase of 365 bytes per call at 20,000 (+5.3%) and 384 at 32,000 (+5.1%). The counter covers the entire mixed client workload including the shared reader. It cannot attribute individual allocations to placement.

### What was timed

The [driver](width/foreach/mixed/compare.patch) compares one [variable binding](width/foreach/PlaceBasket.cs) against the existing per-size typed bindings on [SDK 2e970079](https://github.com/cohesivesystems/cohesive/commit/2e97007924039af147a774027a8554372fcf9c99). Both use the same executable, grouped atomic writes, SDK inventory reader and 12-connection pool. Both input representations and the per-request binding selection are prepared before timing. Conversion to observation values, execution and outcome checks are timed. The detailed trace and wire checks run separately.

Eight fresh databases and client processes each ran both rates and implementations, balancing rate and implementation order twice. Each combination had two warmups of 8,192 order attempts apiece. Timed windows used the same absolute deadlines, 90% inventory reads and 10% order attempts. Every group of eight buyers shuffled two baskets each of 2, 5, 10 and 15 items and contested one or both scarce SKUs first. The replay checked 11,980,800 reads and 1,331,200 attempts (575,888 placements and 755,312 stockouts). The separate preflight also covered eight items, last-line stockouts, outbox conflicts and transition order. Both processes used four PostgreSQL exchanges including commit at two items and five at 5, 8, 10 and 15 items across 2,560 recorded wire samples.

Throughput counts completions in the middle 12.8 seconds. The existing pace check requires at least 98% of that interval’s arrivals completed by count in the interval and at most 2% of total calls outstanding at the final deadline. The driver limits outstanding launches to 8,192 and preserves all delayed requests. The client and PostgreSQL ran on separate CPU sets in the dedicated Linux VM on the Mac. One [excluded trial](width/foreach/mixed/excluded.json) exceeded the predeclared host CPU limits and was repeated at the same index. No timing or allocation result determined inclusion.

Replay the [archive](width/foreach/mixed/validated) with Python 3.13. Fresh collection uses the dedicated Podman VM and `COHESIVE_BENCH_VM_PID` setup below with `--sdk /path/to/cohesive --work /path/to/new-directory`.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study foreach-mixed
```

## Variable-size baskets with one atomic process

[PlaceBasket.cs](width/foreach/PlaceBasket.cs) uses one `foreach` for stock debits and a second for reservations. It submits the header between the loops and enqueues one event at the end. [SDK ea078d04](https://github.com/cohesivesystems/cohesive/pull/1186) builds a single finite graph with a branch for each permitted length. The declared bound is 16. The [fixture](width/foreach/variable.patch) replaces the fixed input records and per-size process types. Existing measurements keep their original sources and pins.

One binding handled all 16 nonempty lengths in the correctness checks. For each length and each of Cohesive, EF Core and Npgsql, the fixture checked a successful order, insufficient stock on the final line and a conflict on the final outbox key. It verified the database state including the other tenant after each attempt. For Cohesive the fixture also checked the selected branch, transition identities, order, results and terminal trace. A successful 16-line order has 34 completed operations.

The [wire study](width/foreach/validated/summary.json) used separate single-connection pools, eight warmups and 32 recorded placements per implementation and length. It checked 1,536 orders against expected PostgreSQL command tags and synchronization boundaries. The counts include commit.

| Basket size | Cohesive | EF Core | Raw Npgsql |
| --- | ---: | ---: | ---: |
| 1 | 3 | 3 | 3 |
| 2 | 4 | 4 | 4 |
| 3 | 5 | 5 | 5 |
| 5 | 5 | 7 | 7 |
| 10 | 5 | 12 | 12 |
| 16 | 5 | 18 | 18 |

Cohesive used five exchanges for every length from 3 through 16. The grouped route starts at four lines. The controls use one inventory exchange per line followed by creation and commit. This single native trial checks semantics and physical batching. It does not measure sustained throughput or tail latency. The SDK tests separately cover empty and oversized arrays. An empty array skips the loops and still executes surrounding transitions, so callers that prohibit empty orders need a domain rule.

Replay with Python 3.13. To collect again, append `--sdk /path/to/cohesive --work /path/to/new-directory` with Docker running.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study variable-baskets
```

## Does grouped placement still have a p99 penalty?

**A short warmup left real first-pass bursts. The comparison with raw Npgsql reversed after longer warmups.** The SDK stayed at [d1b21cf3](https://github.com/cohesivesystems/cohesive/commit/d1b21cf38538e03a02ef7e9fd41ebab41a356621) throughout. No change to atomicity, batching or execution evidence was needed.

The original 11.43 vs 6.91 ms compared separate medians. Cohesive actually had lower scheduled order p99 in two of the three pairs. In the one loss, 313 of its 320 slowest orders were scheduled in the first second. We repeated the comparison with command tracing disabled, using 12 connections, scarce items first, 2/5/10/15-line baskets and 20,000 scheduled calls/s. Each 16-second window contains 288,000 reads and 32,000 attempts. Order p99 includes the wait to launch and both placement and stockout outcomes.

### Separating first-pass bursts from sustained performance

The [short-warmup study](width/mixed/traffic/saturation/isolated/upper/profile/rejections/tail/validated/summary.json) used all six implementation orders, one per fresh database. Each process ran the same schedule a second time with the implementation order reversed and a fresh pool. Each pass used two warmups of 128 attempts per implementation. The [follow-up](width/mixed/traffic/saturation/isolated/upper/profile/rejections/tail/warm/validated/summary.json) repeated the first passes on six new databases, increasing each warmup to 8,192 attempts with the same nine reads per attempt. Each cell gives **Cohesive / raw Npgsql scheduled order p99 in ms**.

| First-pass order | Short warmup | Short warmup, reversed second pass | Longer warmup |
| --- | ---: | ---: | ---: |
| Cohesive, EF, Npgsql | 22.58 / 7.41 | 5.98 / 7.06 | 6.21 / 48.94 |
| EF, Npgsql, Cohesive | 6.38 / 7.49 | 6.34 / 7.60 | 5.72 / 7.18 |
| Npgsql, Cohesive, EF | 14.75 / 8.21 | 5.85 / 7.38 | 6.04 / 7.49 |
| Npgsql, EF, Cohesive | 8.48 / 9.05 | 6.66 / 8.63 | 6.51 / 7.56 |
| Cohesive, Npgsql, EF | 49.42 / 7.35 | 6.06 / 7.95 | 6.42 / 7.85 |
| EF, Cohesive, Npgsql | 19.27 / 7.70 | 5.94 / 7.39 | 5.98 / 7.10 |

Cohesive had lower p99 in 8/12 short-warmup windows. All four losses came on the first pass. In each loss the slowest 320 orders all fell in the first five seconds, and read p99 peaked in the same second as the largest concentration of slow orders. Those orders averaged 18.45–54.29 ms inside the call across the four losses, versus 0.81–12.00 ms waiting to launch. The median of the 16 one-second order p99s favored Cohesive in every window. The whole-window result was sensitive to the bursts. Taking the geometric mean of the two ratios per database favored Cohesive in only 2/6 databases (two-sided sign test p = 0.6875).

With longer warmups Cohesive had lower order p99 in 6/6 databases. The median within-pair ratio was 0.812, **18.8% lower**, with a median difference of −1.44 ms. The 48.94 ms Npgsql spike is included. Omitting that pair as a sensitivity check gives 18.2% lower across the other five. The two-sided sign test gives p = 0.03125 for six pairs. Treat this as exploratory because we chose the follow-up after seeing the bursts and ran it separately. The evidence does not distinguish JIT, cache warming, managed pauses or other scheduling effects. These results describe warmed traffic on this host and leave startup latency an open concern.

| Longer warmup, median per implementation | Cohesive | Raw Npgsql | EF Core |
| --- | ---: | ---: | ---: |
| Scheduled order p99, ms | 6.13 | 7.52 | 10,820 |
| Scheduled read p99, ms | 2.81 | 2.75 | 10,816 |
| Middle-window completions/s | 20,001 | 20,000 | 12,020 |
| Windows keeping pace | 6/6 | 6/6 | 0/6 |
| Client CPU µs/call | 145.3 | 151.7 | 272.5 |
| Bytes/call | 6,943 | 3,560 | 37,084 |

EF Core accumulated a backlog at this rate. Cohesive and Npgsql both kept pace in all 18 windows. Their longer-warmup p99s were 6.35 vs 7.81 ms on committed orders and 5.86 vs 7.26 ms on stockouts. Across both studies the harness checked 15,552,000 reads, 753,117 placements and 974,883 rejections. Both studies retain the wire, evidence, rollback and final-state checks. Three short-warmup attempts failed the [host activity checks](#host-activity-and-replay) and were repeated with the same schedule. Their [resource records and digests](width/mixed/traffic/saturation/isolated/upper/profile/rejections/tail/excluded.json) are separate. No latency threshold excluded a window.

Replay both sets of raw clocks and checks from the repository root.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study grouped-tail
python3 -m cohesive_evals.order_batching "$probe" --study grouped-warm
```

## Stockouts and grouped inventory updates at 20,000 calls/s

**Waiting for the first inventory command accounted for 89–91% of the extra connection time spent on rejected orders versus raw Npgsql.** That command can be held up by a different buyer who has already acquired the scarce SKU. Grouping the winner’s remaining independent updates shortened that interval. With the new opt-in mode, Cohesive spent less connection time per rejection than raw Npgsql in all three trials.

### What changed under contention

The [baseline](width/mixed/traffic/saturation/isolated/upper/profile/rejections/before/validated/summary.json) uses [SDK main at dfecde1c](https://github.com/cohesivesystems/cohesive/commit/dfecde1c4dd29072edea30c1937216e17581c498) and `PipelinedPrimaryKeyWrites`. The [rerun](width/mixed/traffic/saturation/isolated/upper/profile/rejections/after/validated/summary.json) uses [cohesive#1180 at d1b21cf3](https://github.com/cohesivesystems/cohesive/pull/1180) and [selects](width/mixed/traffic/saturation/isolated/upper/profile/rejections/grouped.patch) `BatchedIndependentUpdates`. Both use twelve connections. These are medians of three trial means with tracing enabled.

| Connection time | Cohesive before | Npgsql before | Cohesive after | Npgsql after |
| --- | ---: | ---: | ---: | ---: |
| Per rejected order | 2.220 ms | 1.449 ms | 0.992 ms | 1.367 ms |
| Per mixed call, all operations | 452.8 µs | 370.7 µs | 321.6 µs | 360.3 µs |
| Per mixed call, rejections only | 124.7 µs | 81.9 µs | 56.2 µs | 77.3 µs |
| First command of rejections | 107.4 µs | 69.2 µs | 43.0 µs | 64.8 µs |
| Of which, overlap with a winner holding the first SKU | 54.8 µs | 31.8 µs | 14.2 µs | 29.9 µs |
| Rollback of rejections | 9.1 µs | 8.1 µs | 8.7 µs | 8.0 µs |

The last three rows use all 320,000 calls in each window as the denominator. Before grouping, the paired extra cost of stockouts was 39.5, 42.8 and 96.7 µs per mixed call. The first commands contributed 35.8, 38.3 and 87.2 µs respectively. After grouping, the differences for stockouts were **−19.4, −21.1 and −21.4 µs**. Across all calls the median within-trial reduction relative to raw Npgsql was 10.5%. Per rejected order it was 27.4%.

The [order clock](width/mixed/traffic/saturation/isolated/upper/profile/rejections/OrderClock.cs) uses Npgsql command and transaction events within each logical connection. The first command includes dispatch, execution, waiting for locks and return to the client. Cohesive uses a locking read and raw Npgsql uses a guarded update. Replay intersects that interval with the period from a winning buyer’s first command completion until it starts committing, only when both first keys match. Overlap is part of command time. It omits locks acquired on subsequent keys and cannot measure exact PostgreSQL wait time. The residual includes application work between commands. The [driver](width/mixed/traffic/saturation/isolated/upper/profile/rejections/commands.patch) also runs with logging disabled.

### Why the winner matters

The first transition still locks, authorizes and evaluates a single inventory row. A first-line stockout therefore avoids the rest of the basket. After an applied debit, eligible distinct rows can be locked in continuation order in one dispatch with the first fenced update. The SDK evaluates their transitions, batches the middle writes and keeps the final update with the creations. Each transition retains its own authorization, decision and execution evidence. A failed order rolls back the whole transaction.

| Lines | 2 | 5 | 8 | 10 | 15 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cohesive round trips before | 4 | 7 | 10 | 12 | 17 |
| Cohesive round trips after | 4 | 5 | 5 | 5 | 5 |

The separate warmed wire probe verifies PostgreSQL command tags and synchronization boundaries on successful private-stock baskets, including the commit. Eight-line baskets are only in that probe. Grouping requires independent updates, pure repeatable authorization and permission to take later locks before earlier decisions. Extra locks can increase contention and deadlock risk. The default behavior is unchanged.

### Uninstrumented results and limits

| Run | Passes | Completions/s | Scheduled order p99 | Client CPU µs/call | Bytes/call |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cohesive before | 2/3 | 19,998 | 186.05 ms | 200.6 | 7,276 |
| Npgsql before | 2/3 | 19,999 | 7.89 ms | 151.2 | 3,575 |
| EF Core before | 0/3 | 12,314 | 10,788 ms | 274.1 | 37,141 |
| Cohesive after | 3/3 | 20,000 | 11.43 ms | 144.2 | 6,940 |
| Npgsql after | 3/3 | 20,000 | 6.91 ms | 150.4 | 3,561 |
| EF Core after | 0/3 | 12,389 | 10,066 ms | 269.3 | 37,324 |

Medians use three fresh database trials per revision with rotating implementation order and alternating plain/traced order. Each 16-second window schedules 90% inventory reads and 10% order attempts with scarce items first. A pass requires at least 98% of scheduled completions over the middle 12.8 seconds and at most 2% unfinished at the final deadline. Both Cohesive and Npgsql reached the offered rate in the rerun. Peak capacity remains unmeasured. The rerun’s median successful orders/s over the entire batch including drain were 867 for Cohesive, 868 for Npgsql and 540 for EF Core. Competitive outcomes vary by buyer.

All six trials passed the [quiet-host checks](#host-activity-and-replay) on the first attempt. Baseline trials ran first with 3.5–6.0% mean background CPU. The rerun had 1.0–1.9%. Tail latency varied widely. Baseline Cohesive order p99 was 186, 14 and 617 ms, and raw Npgsql reached 421 ms in one window. In the rerun, Cohesive’s 15.63, 6.08 and 11.43 ms compare with 31.41, 6.91 and 6.82 ms for Npgsql. These runs cannot isolate how much of the p99 change came from the SDK. Logging shifted median paired throughput by up to 1.5%, so only plain windows support the table.

Replay checked **10,368,000 reads and 1,152,000 attempts** across the [baseline](width/mixed/traffic/saturation/isolated/upper/profile/rejections/before/validated/inputs.json) and [candidate](width/mixed/traffic/saturation/isolated/upper/profile/rejections/after/validated/inputs.json) archives. There were 503,894 commits and 648,106 stockouts. The driver checks inventory, versions, tenant isolation, orders, reservations and outbox rows. Separate preflights cover successful execution traces, final-line rejection and outbox conflicts. Native SDK tests compare sequential and grouped evidence and check authorization and mid-batch SQL failure.

The published mode patch omits one trailing blank context line from the collected patch (SHA-256 `1351f801ab40d8cf0a783619f0e2b5e14204fa1320d83898c46429e3292d2e2a`). Rebuilding reproduced the exact driver sources and all 32 managed binaries. The trial hashes are unchanged.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study rejections-before
python3 -m cohesive_evals.order_batching "$probe" --study rejections-after
python3 -m unittest tests.test_order_placement -k test_stockout
```

## Why Cohesive fell behind at 20,000 calls/s

**Raising the shared Npgsql pool limit from eight connections to twelve cleared the backlog in all three Cohesive trials.** The same SDK handled the offered load. At eight connections, all three runs fell behind again. This isolates a pool limit for this workload. A single rate does not establish peak throughput or a recommended production pool size.

| Implementation | Pool limit | Passes | Completions/s | Unfinished at last deadline | Scheduled order p99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cohesive | 8 | 0/3 | 16,898 | 49,002 | 2,809 ms |
| Cohesive | 12 | 3/3 | 19,999 | 7 | 9.81 ms |
| EF Core | 8 | 0/3 | 11,121 | 144,855 | 12,940 ms |
| EF Core | 12 | 0/3 | 12,252 | 124,974 | 9,996 ms |
| Raw Npgsql | 8 | 3/3 | 20,001 | 5 | 38.23 ms |
| Raw Npgsql | 12 | 3/3 | 20,000 | 3 | 7.31 ms |

The table uses medians of three **uninstrumented** windows per setting. Completions cover the middle 12.8 seconds of each 16-second window. A pass requires at least 98% of scheduled volume in that interval and at most 2% unfinished at the final deadline. Order p99 includes launch delay and stockouts. Median within-trial throughput changes were **+18.4% for Cohesive**, +10.2% for EF Core and effectively flat for Npgsql. Cohesive’s scheduled order p99 with twelve connections ranged from 9.46 to 10.07 ms. Raw Npgsql’s ranged from 6.87 to 15.99 ms.

### Where time went

At eight connections, the median number of Cohesive calls still waiting to launch at the last deadline was **40,834**. The driver limits how far ahead it can launch to 8,192 calls. As the pool filled, delays accumulated both before launch and inside the call. Mean launch delay fell from 956 ms to 0.76 ms with twelve connections (medians across the uninstrumented trials).

The [connection probe](width/mixed/traffic/saturation/isolated/upper/profile/PoolClock.cs) times Npgsql’s logical opening, opened, closing and closed events. Open time includes pool wait, setup and continuation scheduling. Hold time covers everything from opened to closing, including SQL, locks and application work. The totals include the drain. The values below are medians of trial means with tracing enabled.

| Cohesive pool limit | Average connections held | Mean open time | Hold time per mixed call | Available connection time per offered call |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 7.86 | 445 ms | 469 µs | 400 µs |
| 12 | 9.02 | 0.47 ms | 451 µs | 600 µs |

Eight connections supply 8 seconds of connection time per second, or 400 µs per call at this rate. Cohesive used 465–472 µs per call across the three eight-connection trials. With twelve connections the pool could absorb that demand. One traced twelve-connection trial still saw a 100 ms scheduled order p99 and a 7.51 ms mean open time, so tracing is diagnostic only.

**Orders accounted for 92% of the extra time Cohesive held connections compared with raw Npgsql at twelve connections.** Both kept pace at that setting. For each class, we summed its hold times and divided by all 320,000 calls in the window. The table shows paired Cohesive minus Npgsql differences in µs per mixed call. The outcome counts can differ as buyers compete for stock.

| Operation | Trial 1 | Trial 2 | Trial 3 |
| --- | ---: | ---: | ---: |
| Inventory reads | 7.2 | 6.2 | 8.1 |
| Committed orders | 34.8 | 31.7 | 43.8 |
| Rejected orders | 44.6 | 40.9 | 57.9 |
| Total | 86.6 | 78.8 | 109.7 |

Rejected orders contributed the most in all three twelve-connection trials. At eight connections, orders together accounted for 76–86% of the difference and committed orders contributed slightly more than rejections. These clocks cannot separate lock waits from client processing or PostgreSQL execution.

### Controls and replay

The [driver overlay](width/mixed/traffic/saturation/isolated/upper/profile/pool.patch) runs one fixed rate with the same arrivals, 90% inventory reads, 10% order attempts, shared items locked first and baskets of 2, 5, 10 or 15 items. Each database runs both pool sizes with logging off and on in varying order. Each block gets a new data source and warmups. Implementation order rotates across databases. The fixed-rate controls have different preceding traffic from the five-rate sweep below. Raw Npgsql passed 3/3 at eight connections here and 2/3 in that sweep.

Enabling the probe changed median paired throughput by less than 1% in each configuration, but raw Npgsql passed only 2/3 traced windows at eight connections. Each traced call must have exactly one complete connection event sequence. Replay checks that the stages fit the measured duration and that aggregate hold time fits the pool.

The [manifest](width/mixed/traffic/saturation/isolated/upper/profile/validated/inputs.json) pins SDK `3ced3a2d` and one driver build. The [summary](width/mixed/traffic/saturation/isolated/upper/profile/validated/summary.json) covers **10,368,000 reads and 1,152,000 order attempts** (502,733 commits and 649,267 stockouts). Half of the 11,520,000 calls were traced. Three other attempts failed the [physical host CPU checks](#host-activity-and-replay). Their [resource samples and hashes](width/mixed/traffic/saturation/isolated/upper/profile/excluded.json) are separate and their full archives remain local.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study pool-pressure
python3 -m unittest tests.test_order_placement -k test_pool_pressure
```

## Mixed traffic from 16,000 to 24,000 calls/s on a quiet Mac

**Across the two quiet-host sweeps, the highest rates that passed all three trials and every lower tested rate were 16,000 calls/s for Cohesive, 18,000 for raw Npgsql and 10,000 for EF Core.** These are measured points at 2,000-call/s intervals. Each window lasts 16 seconds. A call is one inventory read (90%) or one order attempt (10%), including stockouts.

| Offered calls/s | Cohesive passes | EF Core passes | Npgsql passes | Cohesive completions/s | EF Core completions/s | Npgsql completions/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16,000 | 3/3 | 0/3 | 3/3 | 16,002 | 10,891 | 16,000 |
| 18,000 | 2/3 | 0/3 | 3/3 | 18,002 | 10,877 | 18,001 |
| 20,000 | 0/3 | 0/3 | 2/3 | 16,841 | 11,126 | 19,997 |
| 22,000 | 0/3 | 0/3 | 0/3 | 17,134 | 11,077 | 19,669 |
| 24,000 | 0/3 | 0/3 | 0/3 | 17,419 | 11,210 | 20,399 |

Completions/s are medians for the middle 12.8 seconds. Small differences above the offered rate reflect arrival offsets and completions crossing the window boundary. A pass requires at least 98% of scheduled volume in that interval and at most 2% unfinished at the last deadline. Scheduled order p99 includes waiting to launch.

- **16,000 calls/s.** Cohesive had 3, 5 and 5 calls unfinished at the final deadline. Its median scheduled order p99 was 8.75 ms, compared with 20.55 ms for Npgsql. Npgsql’s order p99 ranged from 6.18 to 39.49 ms.
- **18,000 calls/s.** The median hides a sustained backlog. Cohesive’s order p99 was 10.70 and 12.38 ms in the passing windows. The third completed 16,153 calls/s and order p99 reached 1.67 s. Backlog grew at every one-second sample, from 1,693 after the first second to 28,629 after 16 seconds. At the final deadline 28,545 were unfinished, including 20,372 awaiting launch. Npgsql passed all three windows with a median order p99 of 7.44 ms.
- **20,000 calls/s.** Cohesive had 48,889–50,123 unfinished calls at the final deadline in each window. Npgsql finished two windows with only five outstanding in each, then missed with 14,436 in the third. Both implementations first missed in trial three at their respective boundaries. The results do not isolate the cause.

Replay verified **12,960,000 reads and 1,440,000 order attempts** across three qualifying trials. Of the orders, 626,029 committed and 813,971 were rejected. The [rate overlay](width/mixed/traffic/saturation/isolated/upper/upper.patch) keeps the SDK, images, eight-connection pool, workload and [host checks](#host-activity-and-replay) from the 6,000–14,000 sweep. Each grid ran separately. The upper grid alone has no passing EF Core rate.

| Trial | Pre-run mean background CPU | Trial mean | Busiest six-sample mean during trial |
| --- | ---: | ---: | ---: |
| First | 7.70% | 2.28% | 8.18% |
| Second | 4.31% | 1.44% | 8.34% |
| Third | 9.94% | 3.19% | 12.80% |

Eight attempts exceeded the physical host CPU limits during collection. We repeated the same schedules and kept the first qualifying run of each. The [exclusion record](width/mixed/traffic/saturation/isolated/upper/excluded.json) contains anonymous resource samples and archive hashes for the eight omitted attempts. The full excluded archives remain local. Only the three qualifying archives contribute to the [summary](width/mixed/traffic/saturation/isolated/upper/validated/summary.json) and [trial manifest](width/mixed/traffic/saturation/isolated/upper/validated/inputs.json).

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study saturation-upper
python3 -m unittest tests.test_order_placement -k test_saturation_upper
```

## Mixed traffic from 6,000 to 14,000 calls/s on a quiet Mac

**Cohesive and raw Npgsql kept pace in all three trials at every rate through 14,000 calls/s.** EF Core passed all three through 10,000, two at 12,000 and none at 14,000. The higher-rate sweep above tests where each began to fall behind.

| Offered calls/s | Cohesive passes | EF Core passes | Npgsql passes | Cohesive order p99 | EF Core order p99 | Npgsql order p99 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6,000 | 3/3 | 3/3 | 3/3 | 7.43 ms | 8.32 ms | 5.86 ms |
| 8,000 | 3/3 | 3/3 | 3/3 | 6.11 ms | 9.71 ms | 5.65 ms |
| 10,000 | 3/3 | 3/3 | 3/3 | 6.84 ms | 8.98 ms | 5.82 ms |
| 12,000 | 3/3 | 2/3 | 3/3 | 8.23 ms | 173.13 ms | 7.30 ms |
| 14,000 | 3/3 | 0/3 | 3/3 | 9.70 ms | 5,166.74 ms | 6.36 ms |

Order p99 is the median of the three per-window 99th percentiles measured from the scheduled arrival, including time waiting to launch. At 14,000 calls/s, Cohesive completed a median of 14,000 calls/s during the middle 12.8 seconds and had 16, 7 and 6 calls unfinished at the last deadline. Npgsql also completed 14,000 calls/s. EF Core completed 10,526 calls/s and had a median of 57,471 calls unfinished, including 49,328 awaiting launch. Its multi-second p99 includes that backlog.

The severe 14,000 calls/s slowdown in the wider sweep did not recur. At 8,000 calls/s, Cohesive’s order p99 ranged from 5.96 to 6.39 ms here, down from 10.4–105.5 ms. At 14,000 the range was still 7.32–22.12 ms for Cohesive and 5.64–41.34 ms for Npgsql. The earlier and narrower sweeps also differ in rate order and preceding load, so these results cannot establish how much of the difference came from competing work.

Replay verified **6,480,000 reads and 720,000 order attempts**, including 313,542 commits and 406,458 stockouts. All three measured trials passed the resource checks. Three earlier waits for a quiet minute expired before timing began.

| Trial | Pre-run mean background CPU | Trial mean | Busiest six-sample mean during trial |
| --- | ---: | ---: | ---: |
| First | 9.33% | 5.69% | 14.37% |
| Second | 8.64% | 4.20% | 7.41% |
| Third | 0.66% | 0.69% | 2.44% |

### Host activity and replay

The [rate overlay](width/mixed/traffic/saturation/isolated/narrow/narrow.patch) changes only the five offered rates. The SDK, images, 90% inventory read / 10% order mix, eight-connection pool, 16-second windows, launch limit, arm rotations, checks and three-window pass rule match the [wider sweep](#sustained-mixed-traffic-on-isolated-vm-resources) below. Each trial uses a fresh database. Lower rates use fewer independent buyer groups to keep the duration constant.

The same 18-core Mac hosted a dedicated Linux VM. To measure competing load, the collector sampled macOS `ps` CPU estimates every five seconds, excluded just that VM’s process and divided the remaining total by the physical core count. For both the minute before each trial and the trial itself, mean background CPU had to stay at or below 10% and every rolling six-sample mean at or below 15%. A missed interval also invalidates the trial. Samples span warmups, timing, database checks and profiling. They measure host CPU competition and can miss brief spikes, disk activity and thermal changes.

[Replay summary](width/mixed/traffic/saturation/isolated/narrow/validated/summary.json) · [Trial and build hashes](width/mixed/traffic/saturation/isolated/narrow/validated/inputs.json)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study saturation-narrow
python3 -m unittest tests.test_order_placement -k test_saturation
```

For fresh collection, use the dedicated Podman VM setup below on macOS with one logical CPU per physical core. Set `COHESIVE_BENCH_VM_PID` to the PID of that VM’s `krunkit` process, and use its matching Docker-compatible socket. Add `--sdk /path/to/cohesive --work /new/scratch` to the first command. Replay works without a VM or host PID.

## Sustained mixed traffic on isolated VM resources

**Cohesive and raw Npgsql kept pace at 8,000 calls/s in all three 16-second windows. Both passed twice at 14,000.** EF Core passed twice at 8,000, the lowest rate tested, so this sweep leaves its reliable range unresolved. No implementation kept pace at 20,000 or above. These are observations from three runs on a shared Mac. They do not establish a deployment limit.

| Offered calls/s | Cohesive passes | EF Core passes | Npgsql passes | Cohesive completions/s | EF Core completions/s | Npgsql completions/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8,000 | 3/3 | 2/3 | 3/3 | 8,001 | 8,000 | 8,001 |
| 14,000 | 2/3 | 0/3 | 2/3 | 14,000 | 6,818 | 14,000 |
| 20,000 | 0/3 | 0/3 | 0/3 | 14,231 | 9,955 | 15,984 |
| 25,000 | 0/3 | 0/3 | 0/3 | 16,558 | 9,928 | 18,582 |
| 32,000 | 0/3 | 0/3 | 0/3 | 16,248 | 10,248 | 20,107 |

Completions/s are medians for the middle 80% of each window. The pass counts use individual windows. The distinctions matter at three rates.

* **8,000 calls/s.** Cohesive’s median scheduled p99 was 5.5 ms for reads and 13.3 ms for orders. Order p99 varied from 10.4 to 105.5 ms despite passing every window. EF Core completed 6,845 calls/s in its first window, then kept up in both remaining windows.
* **14,000 calls/s.** Cohesive finished with six outstanding calls in each of the first two windows. In the third it completed 7,888 calls/s during the middle interval and had 95,891 unfinished at the final deadline, including 87,736 awaiting launch. Npgsql also missed in the third window, with 4,663 unfinished. The median alone hides both misses.
* **25,000 calls/s.** The earlier short repeat passed six times for Cohesive. Here its three middle-window rates were 17,104, 16,558 and 6,346 calls/s. Median drain time was 8.08 s for Cohesive, 25.75 s for EF Core and 5.10 s for Npgsql. The long windows provide no support for treating 25,000 calls/s as sustainable in this setup.

Replay checked **12,830,400 reads and 1,425,600 order attempts**. Of the orders, 618,954 committed and 806,646 were rejected. No neighboring container activity, CPU throttling or OOM events were observed in the dedicated VM. Peak client and PostgreSQL memory stayed below 2.1 and 1.7 GiB respectively. The Mac’s one-minute load average still ranged from 9.0 to 16.6 at trial boundaries. The cause of the third trial’s slowdown remains unresolved.

An initial attempt in the shared Docker Desktop VM exited with status 134 during unrelated container activity. No usable timings were recovered and the cause is unknown. All reported trials used the same rebuilt driver, which streams JSON output after timing to reduce peak memory.

### What the sustained test measures

Each of three fresh PostgreSQL databases runs all three implementations at 8,000, 14,000, 20,000, 25,000 and 32,000 calls/s. Each rate has two 128-order warmups per implementation and one measured window per database. The starting rate rotates. Each implementation runs first, second and third once per rate. All three receive identical deadlines and basket contents within a trial. There are eight pooled connections per implementation during its turn. A call is an inventory read (90%) or an order attempt (10%), including stockouts. Groups of eight buyers share two scarce items and use 2-, 5-, 10- and 15-line baskets with shared locks first.

Each measured window schedules 16 seconds of arrivals. The same two checks from the short sweeps apply to each window. In the middle 12.8 seconds, the completion count must reach 98% of the scheduled arrivals in that interval. At the last scheduled deadline, at most 2% of all calls may be unfinished. That allowance now corresponds to **320 ms of offered traffic**. Passing says little about tail latency on its own. We require all three windows to pass at a rate and at every lower tested rate. The table describes these tested points only.

The driver retains absolute deadlines and drains all requests. Before reusing a slot after 8,192 launches it waits for that slot’s previous call if necessary. This bounds memory during overload and can delay later submissions behind a slow call. Unlaunched calls count toward backlog. Scheduled latency includes that wait. Each archived run separates unlaunched and in-flight work, shows the number of slot waits and reports backlog just before each whole second.

The client uses Linux vCPUs 2–9 and PostgreSQL uses 10–17 in a dedicated 18-vCPU, 8 GiB Fedora arm64 VM (Podman 6.2.1, libkrun, Linux 7.2.11). Each has a 3 GiB memory limit and zero swap. Replay checks both cgroup snapshots, CPU use, throttling, OOM events, running neighbors at both boundaries and reported Docker starts during the trial. Other jobs continued on the Mac, including in Docker Desktop. The VMs share physical CPUs, storage and thermal conditions. The runtime, duration, affinity, memory limits, launch bounds and number of repetitions changed together from the short sweeps. Cross-study differences cannot be attributed to any one change.

The native driver checks tenant, key, available quantity and revision on every inventory read and reconciles all stock, orders, reservations and outbox rows after each batch. To keep the archive smaller, reads store start deltas, durations and revisions in launch order. Offline replay regenerates the request stream, checks its digest and the full write keys, and fits observed versions to possible atomic commit orders within each group. The conflict, rollback and wire checks remain outside timing.

[Run summaries](width/mixed/traffic/saturation/isolated/validated/summary.json) · [Build and trial hashes](width/mixed/traffic/saturation/isolated/validated/inputs.json) · [Driver](width/mixed/traffic/saturation/isolated/isolated.patch)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study saturation-isolated
python3 -m unittest tests.test_order_placement -k test_saturation
```

To collect, add `--sdk /path/to/cohesive --work /new/scratch` to the first command on a quiet Docker host with cgroup v2, CPUs 2–17 available and room for both containers. The SDK checkout must contain [3ced3a2d](https://github.com/cohesivesystems/cohesive/commit/3ced3a2d315b1a983ea982c93a2184d130a8cbee), the same revision as the short sweeps. The work directory must be new and outside the probe. The run here used a dedicated Podman machine with its Docker-compatible socket selected via `DOCKER_HOST`. The PostgreSQL manifest `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193` and pinned .NET SDK image matched the earlier sweep.

## Short sweeps with 90% inventory reads and 10% order attempts

**Cohesive kept pace through 10,000 calls/s across the tested rates when every sweep had to pass.** That represents 9,000 point reads and 1,000 order attempts per second on eight pooled connections, with shared inventory locked first. At that rate the median was 432 successful orders/s because many buyers encountered stockouts. The corresponding conservative rates were 6,000 calls/s for EF Core and 14,000 for raw Npgsql.

**The same binaries produced substantially different results on repeat.** At 25,000 calls/s, Cohesive went from zero passes to six out of six. The median unfinished count at the last deadline fell from 5,814 to 7.5 calls. Scheduled order p99 fell from 315.8 to 6.2 ms. All three implementations improved on the second broad sweep. The trial archives cannot identify which machine or runtime conditions changed. These short runs, with nominal durations of 0.32 to 5.12 seconds, do not establish a production capacity limit.

| Highest contiguous passing rate (calls/s) | Cohesive | EF Core | Npgsql |
|---|---:|---:|---:|
| Initial sweep | 8,000 | Below 8,000 | 12,000 |
| Additional rates | 18,000 | 14,000 | 18,000 |
| Same-binary repeat | 25,000 | 16,000 | 32,000 |
| All sweeps, requiring repeatability | 10,000 | 6,000 | 14,000 |

### Where the backlog formed

At 32,000 calls/s on repeat, Cohesive completed 29,883 calls/s during the middle window. A median of 1,280 calls remained unfinished at the final deadline, with only 4.5 still awaiting launch. Most backlog had accumulated after entering the client APIs. These clocks include waiting for a connection and do not separate that wait from SDK, network or database time. Scheduled p99 reached 48.7 ms for orders and 47.3 ms for reads.

Each pass count is out of six. Arrows show the initial sweep followed by its same-binary repeat. Single values come from the additional rates. The two rightmost columns give Cohesive medians, with latency measured from scheduled arrival through response, including rejected orders.

| Offered calls/s | Cohesive passes | EF Core passes | Npgsql passes | Cohesive unfinished calls | Cohesive order p99 (ms) |
|---:|---:|---:|---:|---:|---:|
| 4,000 | 6 | 6 | 6 | 10 | 8.6 |
| 6,000 | 6 | 6 | 6 | 8 | 6.4 |
| 8,000 | 6 → 6 | 4 → 6 | 6 → 6 | 8.5 → 8 | 16.5 → 5.7 |
| 10,000 | 6 | 6 | 6 | 7.5 | 5.7 |
| 12,000 | 3 → 6 | 0 → 6 | 5 → 6 | 475.5 → 8 | 50.2 → 5.4 |
| 14,000 | 6 | 5 | 6 | 9.5 | 6.2 |
| 16,000 | 2 → 6 | 0 → 5 | 4 → 6 | 2,262 → 7.5 | 156.4 → 5.4 |
| 18,000 | 5 | 2 | 6 | 6 | 7.9 |
| 20,000 | 1 → 6 | 0 → 3 | 4 → 6 | 3,984.5 → 10 | 229.6 → 6.5 |
| 25,000 | 0 → 6 | 0 → 0 | 1 → 6 | 5,814 → 7.5 | 315.8 → 6.2 |
| 32,000 | 0 → 1 | 0 → 0 | 0 → 6 | 12,526 → 1,280 | 831.8 → 48.7 |
| 48,000 | 0 → 0 | 0 → 0 | 0 → 0 | 12,162 → 8,490 | 600.9 → 279.6 |
| 64,000 | 0 → 0 | 0 → 0 | 0 → 0 | 16,204.5 → 11,956 | 801.6 → 382.5 |

Across nine native trials, replay verified **6,967,296 stock reads and 774,144 order attempts**. Of those attempts, 334,876 committed and 439,268 rolled back. There were 4,396,366 reads overlapping a successful order that touched the same item.

### Load and pass rule

Each run schedules 2,048 order attempts and 18,432 point reads against one eight-connection pool. The shared inventory locks come first. Groups of eight buyers compete for the same two items as in the overlapping-basket study. Within each group, orders keep their 8 ms offsets and reads keep their 12 ms offsets. Increasing load shortens the time **between** groups. This preserves the demand, keys and buyer offsets across rates while letting more groups overlap. Launches follow absolute deadlines even when replies slow down.

A passing run must meet both checks below. The 2% tolerance is a study-specific diagnostic for short bursts.

1. Completions during the middle 80% of the nominal run must reach at least 98% of the arrivals scheduled in that interval. The nominal duration is 20,480 divided by the offered calls per second. Counts use events in the same time window, including completions of calls scheduled earlier.
2. At the final scheduled arrival, no more than 2% of all calls can be unfinished. The count includes calls the driver has yet to launch and calls already awaiting a response. Drain time runs from that last deadline until the final response.

A rate passes in a sweep if at least five of six runs pass. Each summary gives the highest contiguous passing rate within that sweep, starting with its lowest rate. For the combined conservative figure, a rate must pass in every sweep that tested it, and so must each lower rate. The additional sweep began at 4,000 and stopped at 18,000. The broad sweeps began at 8,000 and stopped at 64,000. All thresholds use the original per-run counts. The tables show medians of six runs, so the medians alone cannot establish a pass. A call is one inventory read or order attempt, including a stockout. It can involve multiple PostgreSQL exchanges.

### Evidence and replay

All three sweeps ran on [SDK 3ced3a2d](https://github.com/cohesivesystems/cohesive/commit/3ced3a2d315b1a983ea982c93a2184d130a8cbee) and native Linux/PostgreSQL 17.10. The initial sweep covered 8, 12, 16, 20, 25, 32, 48 and 64 thousand calls/s. A second sweep added 4, 6, 10, 14 and 18 thousand to resolve the lower boundary after observing variable results near 8 and 12 thousand. The third sweep repeated the initial grid. The replay checks the original source and binary fingerprints, runtime versions and fresh trial hashes. Each sweep used three fresh databases and processes. Each trial ran two 128-order warmups per case and two measured rounds in opposite rate orders. The starting rate rotated across trials. Each rate saw all six implementation permutations.

The driver reconciled final inventory, revisions, orders, reservations and outbox events after each batch. Replay verified every scheduled key and deadline, successful order and stockout count, and whether all point reads could coexist with atomic commits. Separate preflights and wire profiles ran outside timed batches. The archived per-run results include submitted and unlaunched backlog, read and order latency, completion rates, successful orders and committed lines. The summaries apply the pass rule within each sweep. The table above combines their rates in ascending order.

[Initial sweep](width/mixed/traffic/saturation/validated/summary.json) · [Additional rates](width/mixed/traffic/saturation/fine/validated/summary.json) · [Same-binary repeat](width/mixed/traffic/saturation/repeat/validated/summary.json) · [Driver changes](width/mixed/traffic/saturation/saturation.patch) · [Rate changes](width/mixed/traffic/saturation/fine/rates.patch)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study saturation
python3 -m cohesive_evals.order_batching "$probe" --study saturation-fine
python3 -m cohesive_evals.order_batching "$probe" --study saturation-repeat
python3 -m unittest tests.test_order_placement -k test_saturation
```

For a fresh collection, use `--sdk /path/to/cohesive --work /new/scratch` on the first two study commands, with different new scratch directories outside the probe. Run the repeat with `--reuse /original/sweep/work --work /new/repeat` using the first study’s build directory. The repeat checks assembly hashes against the archived original.

## Inventory reads during order placement

**At nine reads per order attempt, Cohesive was close to raw Npgsql on stock reads and still slower on order placement.** With shared locks first, paired read p99 was 1.3% higher than Npgsql and 26.3% lower than EF Core. Order p99 was 34.2% higher than Npgsql and 11.3% lower than EF Core. These comparisons use actual call duration.

All 387,072 point reads were consistent with the successful orders. Of those reads, 123,651 overlapped a successful call updating the same SKU. Across 110,592 order attempts, 47,900 committed and 62,692 rolled back.

### 90% reads on a shared pool

Each row covers 41,472 stock reads and 4,608 order attempts. The first three timing columns start at actual launch. Scheduled order p99 starts at the planned arrival time. The allocation column includes the whole mix per order attempt.

| Shared locks | Implementation | Read p50 (µs) | Read p99 (µs) | Order p99 (ms) | Scheduled order p99 (ms) | Bytes per attempt including reads | Orders filled |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Cohesive | 145 | 422 | 5.06 | 5.82 | 65,480 | 2,016 |
| First | EF Core | 141 | 673 | 5.77 | 6.60 | 178,434 | 2,004 |
| First | Npgsql | 140 | 394 | 3.34 | 3.97 | 34,167 | 2,000 |
| Last | Cohesive | 140 | 445 | 3.54 | 4.41 | 89,113 | 1,962 |
| Last | EF Core | 141 | 577 | 4.08 | 4.93 | 217,037 | 1,972 |
| Last | Npgsql | 137 | 411 | 2.40 | 3.38 | 39,868 | 1,967 |

With shared locks first, Cohesive beat EF Core on read p99 in 27/36 rounds and on order p99 in 25/36. Against Npgsql the counts were 16/36 and 2/36. Cohesive allocated 62.6% less than EF Core and 92.0% more than Npgsql in paired rounds. Percentages use paired ratios and can differ from ratios of the table medians.

### What changed as reads increased?

These Cohesive results hold the offered order schedule fixed. The rightmost column pairs scheduled order p99 with the write-only control at the same lock position.

| Shared locks | Read share | Reads per attempt | Order launch lag p99 (ms) | Order call p99 (ms) | Scheduled order p99 (ms) | Paired change vs write-only |
|---|---:|---:|---:|---:|---:|---:|
| First | 0% | 0 | 2.11 | 5.54 | 6.19 | — |
| First | 50% | 1 | 1.47 | 5.15 | 5.70 | −8.9% |
| First | 80% | 4 | 1.35 | 4.77 | 5.30 | −11.1% |
| First | 90% | 9 | 1.36 | 5.06 | 5.82 | −13.4% |
| Last | 0% | 0 | 2.05 | 3.50 | 4.68 | — |
| Last | 50% | 1 | 1.45 | 3.70 | 4.51 | −5.7% |
| Last | 80% | 4 | 1.34 | 3.62 | 4.34 | −7.2% |
| Last | 90% | 9 | 1.58 | 3.54 | 4.41 | −6.4% |

The driver launched orders closer to their deadlines under mixed traffic. At 90% reads with shared locks last, paired scheduled order p99 fell 6.4%, while paired order call p99 rose 5.3% (+17.7%, +6.1%, −13.7% by trial). The results show no consistent increase in scheduled p99 at this offered load. They do not establish that reads speed up writes or estimate saturation throughput.

### Traffic and consistency checks

The 8 ms overlapping-basket workload below is unchanged across the four read loads. Each group of eight buyers competes for two units each of A and B. The shared locks move together before or after the private items. An order needing both locks A before B. Groups start every 12 ms. Adding a block of eight reads per group schedules four point reads of A and four of B uniformly across that 12 ms interval. Extra blocks preserve every earlier deadline. The driver runs all calls against the same eight-connection pool. It uses the Cohesive repository's `TryGetEntity`, a compiled EF Core no-tracking projection and a parameterized Npgsql query.

An attempt counts once even if it rolls back. Read shares are fractions of client calls. Each placement can execute many SQL statements. Reads and orders have separate latency samples. Call latency begins at actual launch, while scheduled latency includes driver delay. Each p99 is the median of 36 batch p99s. Paired effects use the median within-round ratio against the same trial, round and lock policy without reads. The summary's `bytes` and `cpuUs` divide **whole-batch** application costs, including all stock reads, by the number of order attempts. The paced rates include deliberate waits.

Replay reconstructs the combined launch sequence, keys and targets. It checks the tenant, available quantity and revision of each response. Within each group, at most four orders commit. Replay tries their possible orders and requires a commit time within each successful call that fits all observed revisions. A purchase of both items must change both at the same instant. This tests whether the sampled point reads are consistent with atomic commits. It cannot establish isolation for unobserved states or other workloads. The driver also reconciles inventory, revisions, order headers, reservations and outbox events after each batch.

Three fresh native Linux/PostgreSQL 17.10 trials used [SDK 3ced3a2d](https://github.com/cohesivesystems/cohesive/commit/3ced3a2d315b1a983ea982c93a2184d130a8cbee). Each trial included two warmups and 12 timed rounds per case. All six implementation orders ran twice per case. The private-stock wire profiles and success, rejection and conflict preflights ran outside the timed batches.

[Verified summary](width/mixed/traffic/validated/summary.json) · [Trial inputs](width/mixed/traffic/validated/inputs.json) · [Driver changes](width/mixed/traffic/traffic.patch)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study read-write
python3 -m unittest tests.test_order_placement -k test_read_write
```

For a fresh collection, append `--sdk /path/to/cohesive --work /new/scratch` to the first Python command using a new work directory outside the probe.

## Overlapping baskets competing for two scarce items

**Locking the shared items first filled more orders during bursts, but fewer buyers got both items.** With arrivals spread over 8 ms, Cohesive committed 2,075 orders with shared locks first and 1,982 with them last. Those 93 additional orders came from accepting 93 fewer baskets that needed both scarce items. All three trials showed the tradeoff, with differences of 24, 21 and 48 orders.

### Who got the items?

Each row covers 4,608 attempts across 576 groups, including 1,152 buyers who needed both A and B. The serial reference processes requests in scheduled order. The comparison below uses the same 8 ms schedules for all implementations.

| Implementation | Shared locks | Orders filled | Lines filled | Got both out of 1,152 | Serial winners displaced |
|---|---|---:|---:|---:|---:|
| Serial reference | In arrival order | 1,960 | 15,774 | 344 (29.9%) | 0 |
| Cohesive | First | 2,075 | 16,600 | 229 (19.9%) | 172 |
| Cohesive | Last | 1,982 | 11,752 | 322 (28.0%) | 527 |
| EF Core | First | 2,084 | 16,847 | 220 (19.1%) | 185 |
| EF Core | Last | 1,979 | 12,150 | 325 (28.2%) | 482 |
| Npgsql | First | 2,061 | 16,402 | 243 (21.1%) | 175 |
| Npgsql | Last | 1,983 | 12,768 | 321 (27.9%) | 432 |

Moving the shared locks first increased total committed orders by 4.7% and committed lines by 41.3% for Cohesive. With shared locks last, acceptance was 68.2% for two-line baskets and 19.4% for fifteen-line baskets. With shared locks first, those rates were 45.6% and 44.7%. The first policy reduced the effect of basket size but still favored buyers who needed only one scarce item.

The similar totals for buyers needing both items under shared locks last and serial execution hide a change in who won. Cohesive rejected 118 of the 344 buyers who would have received both items in scheduled order. Another 96 buyers got both instead.

### How arrival spacing changes the result

| Window | Serial orders | Cohesive orders first / last | Got both first / last | Lines first / last | Serial winners displaced first / last |
|---|---:|---:|---:|---:|---:|
| Simultaneous | 1,955 | 2,196 / 1,984 | 108 / 320 | 17,471 / 8,828 | 365 / 951 |
| 8 ms | 1,960 | 2,075 / 1,982 | 229 / 322 | 16,600 / 11,752 | 172 / 527 |
| 40 ms | 1,960 | 1,984 / 1,962 | 320 / 342 | 15,913 / 14,579 | 52 / 166 |
| 200 ms | 1,960 | 1,961 / 1,960 | 343 / 344 | 15,746 / 15,461 | 12 / 43 |

**Timing varied too much for a speed recommendation.** At 8 ms the median scheduled-to-response p99 for Cohesive was 16.52 ms with shared locks first and 11.08 ms with them last. Trial medians were 14.93, 25.89 and 15.19 ms first versus 8.04, 34.19 and 7.82 ms last. The direction reversed in trial two. The populations of committed and rejected orders also differed. The verified summary keeps all three trials, including launch delays.

### How to read the comparison

Each group has eight buyers and its own two scarce SKUs, A and B. Three buyers need only A, three need only B and two need both. Each shared SKU has two units. Each line takes one unit. All other SKUs are private. Every group sells exactly two of each shared item, so **orders filled = 4 − orders containing both A and B**. Counting only orders rewards a policy for turning away buyers who need both items. Counting lines also captures the effect on larger baskets.

The serial reference goes through the same buyers in scheduled order, accepting a whole basket if all required items are still available. It breaks simultaneous ties by input position. It is a calculation, with no timed database work. A displaced buyer would have succeeded under that rule but was rejected in the concurrent run. Different sets of winners can yield identical order totals.

The driver independently shuffles requirements and basket sizes (two each of 2, 5, 10 and 15 lines) and reuses the same random offsets across windows. All three implementations receive the same requests and deadlines. The shared locks move together before or after the private locks. Orders needing both always take A before B. A buyer needing only B can reach B while a buyer needing both waits for A. The benchmark observes calls and outcomes, without measuring PostgreSQL lock grants.

Each batch schedules 16 groups at 12 ms intervals with independent uniform offsets inside the chosen window. The driver launches without waiting for earlier replies and uses an eight-connection pool. Actual starts can bunch together. The p99 figures are medians of 36 batch p99s over all attempts, including rejected orders. Scheduled latency includes launch delay. The windows are synthetic and the offered load limits measured rates.

### Verification and replay

Three fresh Linux/PostgreSQL 17.10 trials used [SDK 87fd9a05](https://github.com/cohesivesystems/cohesive/commit/87fd9a05d90590ecf0d9577042b2ba11402ce203), tracked EF Core and raw Npgsql. Each trial ran two warmups and 12 timed rounds per case, with each of the six implementation orders twice. The driver reconciled tenant isolation, balances, revisions, orders, reservations and outbox events after every batch. Across 110,592 timed attempts, 48,342 committed and 62,250 rolled back. Separate preflights exercised final-lock rejection, success evidence and 45 duplicate-outbox rollbacks. The 1,440 sequential wire profiles used private inventory outside timed batches.

Replay reconstructs each basket and schedule, verifies both stock balances per group and rejects stockouts that finished before enough competing buyers had started. The tests independently identify shared keys by frequency and replay the serial policy from recorded requests.

[Verified summary](width/mixed/shared/validated/summary.json) · [Inputs](width/mixed/shared/validated/inputs.json) · [Driver changes](width/mixed/shared/shared.patch)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study shared-stock
python3 -m unittest tests.test_order_placement -k test_shared_stock
```

To collect new trials, append `--sdk /path/to/cohesive --work /new/scratch` to the first Python command with a new scratch directory outside the probe.

## Mixed baskets with independently scheduled arrivals

**Small baskets kept a substantial advantage during short bursts when the popular item was locked last.** With arrivals spread over 8 ms, Cohesive accepted 62.9% of two-item baskets and 36.0% of fifteen-item baskets. Locking the popular item first brought those rates to 49.6% and 50.4%. At 200 ms the winners closely followed scheduled order either way. EF Core and Npgsql showed the same pattern.

### Which buyers got stock?

Each Cohesive row covers 576 groups with four winners each and 1,152 attempts per size. The last column counts winners scheduled fifth through eighth within their group. For the 0 ms control this is launch position because all deadlines tie.

| Arrival window | Popular lock | 2 items | 5 items | 10 items | 15 items | Lines per accepted order | Later winners out of 2,304 |
|---|---|---:|---:|---:|---:|---:|---:|
| 0 ms | First | 51.6% | 49.7% | 49.6% | 49.0% | 7.92 | 545 |
| 0 ms | Last | 97.7% | 60.5% | 35.3% | 6.4% | 4.74 | 1,073 |
| 8 ms | First | 49.6% | 49.3% | 50.7% | 50.4% | 8.05 | 181 |
| 8 ms | Last | 62.9% | 55.1% | 45.9% | 36.0% | 7.01 | 290 |
| 40 ms | First | 48.5% | 49.9% | 51.0% | 50.5% | 8.07 | 20 |
| 40 ms | Last | 52.1% | 51.0% | 50.0% | 47.0% | 7.82 | 72 |
| 200 ms | First | 48.6% | 50.3% | 50.6% | 50.4% | 8.06 | 1 |
| 200 ms | Last | 49.3% | 50.6% | 50.3% | 49.8% | 8.01 | 14 |

### How much does arrival order explain?

The shuffle puts 48.5% of two-item baskets and 50.4% of fifteen-item baskets in the first four at every nonzero window. To account for that imbalance, subtract the two sizes’ difference in first-four rates from their difference in acceptance rates. Positive values favor small baskets. All entries are percentage points computed before rounding, using `bySize.placed` and `bySize.early` divided by `bySize.attempts`.

| Window | Cohesive first | Cohesive last | EF Core first | EF Core last | Npgsql first | Npgsql last |
|---|---:|---:|---:|---:|---:|---:|
| 0 ms | −1.4 | +87.3 | −0.3 | +87.6 | −3.0 | +83.6 |
| 8 ms | +1.0 | +28.8 | +0.1 | +28.8 | +1.6 | +24.4 |
| 40 ms | −0.1 | +7.0 | +0.2 | +6.2 | −0.3 | +5.1 |
| 200 ms | +0.1 | +1.4 | +0.2 | +1.0 | 0.0 | +1.0 |

In the three 8 ms trials with the popular lock last, Cohesive's adjusted differences were +23.7, +30.2 and +32.6 points. A small basket has fewer private locks to acquire before reaching the contested item. Moving that item first greatly reduced size bias, though 181 later buyers still won. Applications that promise strict arrival order need an explicit ordering policy.

**Actual starts sometimes bunched together.** At 8 ms with the popular lock last, the median planned gap between buyers four and five was 657 µs. The actual median was 101 µs. Of 290 later winners, 234 came from the 302 groups where those starts were less than 1 ms apart. At 40 ms the actual median gap was 3.29 ms and at 200 ms it was 16.95 ms. These clocks measure entry into the client call. PostgreSQL lock grant times were not observed.

At 8 ms, moving the popular lock from first to last reduced Cohesive's median batch p99 from 5.69 to 3.92 ms measured from actual start, and from 7.02 to 5.60 ms measured from scheduled start. Mean committed lines per order fell from 8.05 to 7.01. The latency samples include stockouts and the winning orders changed.

### What the driver measures

Each of 16 groups has its own popular SKU with eight units for eight buyers. Each buyer needs two units, so exactly four can succeed. Within each group the driver shuffles two baskets each of 2, 5, 10 and 15 items, keeping total demand at 64 lines. All other items are private. Moving the popular lock leaves the order contents unchanged.

Groups start every 12 ms. Within a group, buyers draw independent uniform offsets from the selected window. The same draws are scaled across windows, with a separate random stream for basket sizes. The 0 ms control gives everyone the same target and breaks ties by input position. All three implementations and both lock positions share the same draw for each buyer. The driver launches in target order without waiting for earlier responses. Groups can overlap and requests can queue for the eight pooled connections. The data describe this synthetic schedule. Timer resolution affects actual starts, and a wider window also changes how much groups overlap. Rates include deliberate idle time and cannot estimate peak throughput.

Three fresh Linux/PostgreSQL 17.10 trials used [SDK 87fd9a05](https://github.com/cohesivesystems/cohesive/commit/87fd9a05d90590ecf0d9577042b2ba11402ce203), tracked EF Core and raw Npgsql. Each trial had two warmups and 12 timed rounds per case, covering all six implementation orders twice. Across 110,592 timed attempts, 55,296 committed and 55,296 rolled back. SQL reconciliation checked inventory and versions, tenant isolation, headers, reservations and outbox events. Preflights covered complete SDK success traces, final-lock rejection and 45 outbox conflicts. The 1,440 sequential wire profiles ran separately. Replay independently reconstructs basket sizes, keys, targets and ranks and verifies capacity and actual launch clocks.

[Verified summary](width/mixed/arrival/validated/summary.json) · [Pinned inputs](width/mixed/arrival/validated/inputs.json) · [Arrival driver](width/mixed/arrival/arrival.patch)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study arrivals
python3 -m unittest tests.test_order_placement -k test_arrival
```

To collect new trials, append `--sdk /path/to/cohesive --work /new/scratch` to the first Python command. The scratch directory must be new and outside the probe.

## Mixed basket sizes competing for one popular SKU

**Under limited stock, locking the popular SKU last let Cohesive commit 78.8% more orders per second but 4.9% fewer order lines per second.** The average accepted basket shrank from 8.08 to 4.36 lines. All three trials showed the drop in line throughput (−4.2%, −3.6%, −6.2%). The same eight buyers requested the same goods in both cases. Only four could buy the popular item.

### Which orders succeeded?

Each row covers 1,152 attempts per basket size. Every order requires two units of the popular item. With the popular row last, small baskets have fewer private rows to lock before reaching it. Every implementation showed a large difference in acceptance by size.

| Implementation | Popular lock | 2 items | 5 items | 10 items | 15 items | Lines per accepted order |
|---|---|---:|---:|---:|---:|---:|
| Cohesive | First | 49.6% | 49.0% | 49.8% | 51.6% | 8.08 |
| Cohesive | Last | 98.3% | 71.3% | 27.7% | 2.8% | 4.36 |
| EF Core | First | 49.1% | 49.5% | 51.1% | 50.3% | 8.05 |
| EF Core | Last | 97.9% | 49.0% | 46.2% | 6.9% | 5.03 |
| Npgsql | First | 50.2% | 50.3% | 49.1% | 50.3% | 7.99 |
| Npgsql | Last | 96.4% | 63.6% | 29.6% | 10.3% | 4.81 |

Locking the popular row first evened out the acceptance rates by size. Launch position still mattered. Cohesive accepted 99.1% of orders launched first in the wave and 18.8% of those launched eighth. With the popular row last those rates were 55.4% and 46.0%. Each size occupied each launch position equally often. These rates describe synchronized bursts with sequential task starts. They do not establish PostgreSQL lock grant order or fairness under independent arrivals.

### Throughput, latency and allocation

With full stock the same move from first to last raised both Cohesive rates by 130.3% for mixed baskets. With limited stock and uniform 8-item baskets, both rose 44.5%. Only the mixed, limited case lets the winning basket sizes change how many lines commit. Here the SDK led EF Core on committed orders/s in 32/36 rounds but on committed lines/s in just 9/36.

| Baskets | Stock | Popular lock | SDK orders/s | SDK lines/s | Orders/s vs EF | Lines/s vs EF | p99 vs EF | Bytes vs EF | Orders/s vs Npgsql | Lines/s vs Npgsql |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Uniform | Full | First | 1,108 | 8,864 | +3.6% | +3.6% | +0.7% | −70.0% | −24.5% | −24.5% |
| Uniform | Full | Last | 2,239 | 17,909 | +26.5% | +26.5% | −8.4% | −69.9% | −23.8% | −23.8% |
| Uniform | Limited | First | 975 | 7,802 | +2.1% | +2.1% | +2.4% | −66.3% | −24.6% | −24.6% |
| Uniform | Limited | Last | 1,426 | 11,412 | +10.1% | +10.1% | −6.6% | −60.0% | −22.5% | −22.5% |
| Mixed | Full | First | 1,099 | 8,794 | +3.7% | +3.7% | +2.5% | −69.1% | −24.2% | −24.2% |
| Mixed | Full | Last | 2,473 | 19,781 | +27.5% | +27.5% | −13.1% | −69.0% | −21.3% | −21.3% |
| Mixed | Limited | First | 964 | 7,811 | +0.6% | +2.2% | −3.1% | −65.0% | −24.4% | −23.3% |
| Mixed | Limited | Last | 1,768 | 7,316 | +7.5% | −7.5% | −2.8% | −59.3% | −18.6% | −28.9% |

Rates count committed orders and their reserved lines. Latency and allocation cover all attempts, including rolled-back orders. With limited stock in mixed baskets, moving the popular lock to the end reduced Cohesive p99 by 40.9% while increasing allocation per attempt by 35.6%. Rejected orders in this schedule already processed their private rows. Rates are medians, and percentage differences use median within-round ratios, so the two calculations can differ.

### Method and replay

- Each eight-buyer wave has two baskets each of 2, 5, 10 and 15 items, or eight 8-item baskets. Either way the wave requests 64 lines, including 16 units of a single popular SKU. Other keys are private. Full stock supplies all 16 popular units and limited stock supplies eight. A new popular key per wave prevents earlier outcomes from affecting later waves.
- The driver rotates sizes over eight launch positions, with each mixed size appearing four times per position in each 128-attempt batch. The first and last schedules preserve header contents, reservation IDs and SKU quantities. The measurements cover three fresh Linux/PostgreSQL 17.10 trials on [SDK 87fd9a05](https://github.com/cohesivesystems/cohesive/commit/87fd9a05d90590ecf0d9577042b2ba11402ce203). Each case has two warmups and 12 timed rounds per trial, covering all six implementation permutations twice. The SDK retains execution history. The tracked EF Core and raw Npgsql implementations match the durable effects.
- The trials checked 110,592 attempts (82,944 commits and 27,648 rejections). Each batch reconciles stock, versions, tenant isolation, order headers, reservations and events against the scheduled winners. Replay reconstructs all requested keys, launch slots and per-wave capacity. Preflights cover successful traces, last-line rejection and 45 outbox conflicts. The 1,440 sequential wire profiles separately check successful writes with private inventory at each size.

[Verified results](width/mixed/validated/summary.json) · [Inputs](width/mixed/validated/inputs.json) · [Basket schedule and checks](width/mixed/BasketMix.cs) · [Driver changes](width/mixed/mix.patch)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study mixed-width
python3 -m unittest tests.test_order_placement -k test_mixed_width
```

To collect fresh trials, add `--sdk /path/to/cohesive --work /new/scratch/directory` to the first command. The SDK checkout must contain the merge commit above.

## Ordered writes at the same basket size

**With eight buyers sharing the last SKU, the revised SDK processed 6.8% more 15-item orders and 8.4% more 16-item orders per second.** The respective p99 reductions were 10.4% and 10.9%. The database probe confirmed one fewer round trip in every 15- and 16-item placement. The revised SDK sends the last stock update and all 17 or 18 inserts together. At 13 and 14 items both revisions already used one write exchange.

### Published SDK revisions

The first three percentage columns compare the revised SDK with the previous SDK at the same size and layout across four pairs of fresh processes. The remaining columns compare the revised SDK with EF Core or Npgsql in the same process. Each cell uses the median of 48 paired round ratios. Lower latency and allocation are better.

| Final SKU | Items | SDK trips | Rate vs old | p99 vs old | Bytes vs old | Rate vs EF | p99 vs EF | Bytes vs EF | Rate vs Npgsql |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Shared | 13 | 15 → 15 | −4.5% | +3.9% | 0.0% | +28.9% | −21.7% | −69.7% | −26.5% |
| Shared | 14 | 16 → 16 | −4.4% | +4.6% | 0.0% | +29.5% | −15.8% | −69.6% | −27.4% |
| Shared | 15 | 18 → 17 | +6.8% | −10.4% | −0.4% | +29.5% | −17.6% | −69.5% | −28.0% |
| Shared | 16 | 19 → 18 | +8.4% | −10.9% | −0.6% | +28.9% | −14.4% | −70.0% | −28.6% |
| Disjoint | 13 | 15 → 15 | −4.6% | +2.1% | 0.0% | +15.7% | −16.0% | −69.6% | −23.3% |
| Disjoint | 14 | 16 → 16 | −6.8% | −1.3% | +0.1% | +11.4% | −9.8% | −69.5% | −25.1% |
| Disjoint | 15 | 18 → 17 | +0.6% | −1.7% | −0.6% | +10.2% | −11.6% | −69.5% | −24.8% |
| Disjoint | 16 | 19 → 18 | −5.4% | +4.0% | −0.7% | +12.7% | −18.8% | −70.0% | −24.6% |

At both affected sizes with shared stock the revised SDK won 30/48 throughput rounds against the old SDK. Individual 15-item trial differences ranged from −12.9% to +40.6%. The revised SDK led EF Core in 43/48 throughput rounds at 15 and 42/48 at 16. Raw Npgsql was fastest. Median post-lock write times in the separate sequential relay fell from 287 to 155 µs at 15 and from 331 to 154 µs at 16. These include forwarding time and exclude COMMIT.

**The cross-process comparison is noisy.** At 16 disjoint items, both unchanged controls also slowed down (EF Core −5.7% and Npgsql −6.7%). The unchanged 13- and 14-item plans lost throughput in both layouts. Use the following within-process comparison to assess the effect of the dispatch limit itself.

### Alternating limits in one process

This diagnostic changes only the bound selected during registration on the revised SDK. The 16- and 32-creation plans share the same pool, database and process and alternate which runs first. Each row is a median of 36 paired rounds. Throughput wins count rounds where the wider plan placed more orders per second.

| Final SKU | Items | Rate | p50 | p99 | Bytes per order | Throughput wins |
|---|---:|---:|---:|---:|---:|---:|
| Shared | 13 | −1.0% | +0.3% | +0.2% | 0.0% | 16/36 |
| Shared | 14 | +0.1% | −0.2% | +0.6% | 0.0% | 18/36 |
| Shared | 15 | +10.1% | −7.7% | −8.6% | −0.4% | 36/36 |
| Shared | 16 | +11.3% | −8.4% | −8.9% | −0.6% | 34/36 |
| Disjoint | 13 | +0.2% | −0.3% | −1.1% | 0.0% | 19/36 |
| Disjoint | 14 | −0.1% | 0.0% | +1.4% | 0.0% | 17/36 |
| Disjoint | 15 | +3.5% | −3.5% | −3.1% | −0.5% | 34/36 |
| Disjoint | 16 | +3.1% | −3.9% | +0.7% | −0.7% | 30/36 |

The revised limit improved shared-SKU throughput in all three trials at 15 items (+10.1%, +9.7%, +10.2%) and 16 items (+8.9%, +11.5%, +12.3%). The smaller disjoint throughput gains are consistent with less time waiting for a shared lock. At 16 disjoint items there was no clear p99 gain. The two unchanged sizes stayed within 1% on throughput.

### What the extra exchange costs

The [prepared-write diagnostic](width/limit/WriteDispatch.cs) uses a held final stock lock and the same parameterized PostgreSQL update fence and inserts in both schedules. One schedule sends all statements together. The other waits for the first 16 insert results before submitting the remaining statements. Both drain and check every result, then roll back. The timer excludes connection setup, lock acquisition, statement preparation and rollback. This measures an extra Npgsql submission and reply, including driver and server overhead. It is not a network-only latency measurement.

| Items | Paired median extra time | Median extra time by trial | One dispatch faster |
|---|---:|---|---:|
| 15 | 46.7 µs | 41.6, 41.3, 242.6 µs | 353/384 |
| 16 | 57.1 µs | 47.2, 52.0, 302.3 µs | 353/384 |

Three fresh processes alternate submission order over 128 pairs per size after 32 warmup pairs. The third trial was substantially slower on both arms. All observations are included. The earlier SDK also used different SQL for the remaining creations, so the end-to-end difference includes more than dispatch cost.

### Evidence and replay

- Four alternating pairs of native Linux/PostgreSQL 17.10 runs compare [5d1d6f78](https://github.com/cohesivesystems/cohesive/commit/5d1d6f7886df1d9411f4fe9639bbb8e6ecc7d1ba) and [14944018](https://github.com/cohesivesystems/cohesive/commit/1494401894fd2c1446779eeaa10789a4634f5a38). Only `Cohesive.Adapters.Postgres.dll` changes. Each fresh process includes tracked EF Core and raw Npgsql. Twelve rounds per case rotate through all six implementation orders twice. Each arm places 128 orders in waves of eight after warmup.
- Three additional trials alternate both limits in a single process on the revised SDK. A [test-only switch](width/limit/limit-control.patch) selects the limit at binding time in an exported SDK copy. The [driver](width/limit/paired-control.patch) binds both plans before warmup. The two published SDK revisions run without the switch. Wire checks require the two schedules to agree at 13 and 14 items and differ by exactly one write exchange at 15 and 16.
- The two studies check 294,912 and 73,728 timed placements respectively, plus 3,072 and 768 separate wire profiles. Every timed wave uses sufficient stock. Verification covers committed state, versions and tenant isolation. Separate preflights check successful transition order and output, last-lock stockout and rollback on duplicate event keys. EF Core and Npgsql reproduce the durable effects and omit SDK execution history.
- [SDK #1145](https://github.com/cohesivesystems/cohesive/pull/1145) keeps ordinary dependent SQL chains bounded at 16. A compatible staged update can carry up to 32 ordered creations. The native SDK test compares 34 creations with sequential execution on success and seven conflict positions, including both sides of both boundaries.

[Prepared writes](width/limit/dispatch/validated/summary.json) · [Same-process control](width/limit/control/validated/summary.json) · [Matched revisions](width/limit/comparison.json) · [Previous SDK](width/limit/before/validated/summary.json) · [Revised SDK](width/limit/after/validated/summary.json)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in write-dispatch ordered-limit limit-control
do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement -k test_write_dispatch -k test_ordered_limit -k test_limit_control
```

For new measurements, add `--sdk /path/to/cohesive --work "/new/scratch/$study"` to the collection command. The parent directory must exist and the checkout must contain both SDK commits.

## Earlier 16-creation baseline on 5d1d6f78

**The first extra write exchange matters most when buyers share the last SKU.** Going from 14 to 15 items lowered Cohesive throughput by 14.0% and raised p99 by 16.2% with a shared final SKU. The throughput drop appeared in 31 of 36 rounds and in all three trials (16.6%, 16.7% and 11.5%). EF Core and Npgsql throughput fell by 2.7% and 2.8%. With disjoint stock the same step cost 3.9%, 3.5% and 3.8% respectively.

The [PostgreSQL planner](https://github.com/cohesivesystems/cohesive/blob/5d1d6f7886df1d9411f4fe9639bbb8e6ecc7d1ba/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicCreationBatch.cs) allows 16 creations per batch. A 14-item basket fills it with one header, 14 reservations and one outbox event. With 15 items the event travels alone after the first batch. With 16 items the final reservation and event travel together in the second exchange. In both cases the last inventory row stays locked for an extra exchange before COMMIT.

| Items | SDK creation groups | SDK trips | EF Core / Npgsql trips | SDK median post-lock writes |
|---:|---|---:|---:|---:|
| 13 | 15 | 15 | 15 | 170 µs |
| 14 | 16 | 16 | 16 | 165 µs |
| 15 | 16 + 1 | 18 | 17 | 282 µs |
| 16 | 16 + 2 | 19 | 18 | 210 µs |

The separate PostgreSQL probe confirms the extra exchange. Its write interval excludes COMMIT. A larger basket also adds a lock, a debit and a reservation, so these timings cannot isolate the exact cost of the batch limit. For context, the adjacent 13→14 and 15→16 steps lowered Cohesive throughput with shared stock by 2.4% and 2.3%.

### Eight buyers, full stock

Orders/s are medians per implementation. Differences are medians of ratios paired within a round, which can differ from ratios of the displayed medians. Lower p99 and bytes per order are better.

| Final SKU | Items | SDK orders/s | EF orders/s | Npgsql orders/s | Rate vs EF | p99 vs EF | Bytes vs EF | Rate vs Npgsql |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Shared | 13 | 1,587 | 1,267 | 2,192 | +27.0% | −13.4% | −69.7% | −27.3% |
| Shared | 14 | 1,508 | 1,186 | 2,051 | +29.5% | −19.1% | −69.6% | −26.9% |
| Shared | 15 | 1,291 | 1,142 | 1,979 | +16.7% | −10.8% | −69.4% | −35.2% |
| Shared | 16 | 1,323 | 1,100 | 2,026 | +16.3% | −7.0% | −69.9% | −34.6% |
| Disjoint | 13 | 2,753 | 2,335 | 3,705 | +14.6% | −18.0% | −69.6% | −23.9% |
| Disjoint | 14 | 2,554 | 2,336 | 3,402 | +10.1% | −12.7% | −69.5% | −25.6% |
| Disjoint | 15 | 2,422 | 2,199 | 3,272 | +9.5% | −13.1% | −69.3% | −27.8% |
| Disjoint | 16 | 2,215 | 1,961 | 3,018 | +12.6% | −16.1% | −69.8% | −29.0% |

### Method and replay

Three fresh native Linux trials used the [merged SDK](https://github.com/cohesivesystems/cohesive/commit/5d1d6f7886df1d9411f4fe9639bbb8e6ecc7d1ba) with PostgreSQL 17.10. Each trial ran two warmups and twelve measured rounds per case, covering all six implementation permutations twice. Eight buyers placed 128 orders per implementation and round in waves of eight. They locked in line order with either disjoint stock or one shared final SKU per wave. Every timed order had sufficient stock.

- All 110,592 timed placements reconciled exact inventory balances, revisions, tenant separation, headers, reservations and events. Inputs were prepared outside the timers. The SDK retained its execution evidence. The tracked EF Core domain model and raw Npgsql matched the durable effects and omitted the SDK execution history.
- Each size and implementation had separate checks for success, insufficient stock on the last line and a duplicate outbox key. All 36 outbox conflicts preserved the prior event and rolled back the other changes, including writes sent in an earlier exchange. The SDK check requires one failure on the event transition and the full operation count. The success check verifies operation values, sequence and terminal output.
- A separate single-connection relay ran after direct timing. It checked 1,152 warmed orders using PostgreSQL command completions through COMMIT. A connection reset and BEGIN share the first lock exchange. Relay timings include forwarding overhead and exclude concurrent lock waits.

[Typed processes](width/limit/LimitProcesses.cs) · [Conflict checks](width/limit/Conflict.cs) · [Trial manifest](width/limit/validated/inputs.json) · [Verified summary](width/limit/validated/summary.json)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study batch-limit
python3 -m unittest tests.test_order_placement -k test_batch_limit
```

For a new collection, add `--sdk /path/to/cohesive --work /new/scratch/directory` to the first command. The checkout must contain the SDK merge commit.

## Planning creation batches in execution order

**With nine inventory locks and a shared final SKU, the revised planner raised throughput 53.4%, reduced p99 latency 36.0% and allocated 1.9% fewer bytes per order.** Throughput improved in 47 of 48 matched rounds and p99 improved in 45. Across the four pairs the throughput gains ranged from 43.6% to 54.4%. The unchanged EF Core and Npgsql arms moved −0.9% and −0.7% overall on throughput.

The old planner let transition 10 claim the reservations and outbox event before transition 9 could group them with the order header. Following the execution edges keeps all eleven creations together. They travel with the final stock update in one exchange. At nine locks this cut the median time spent on writes after locking from 285 to 116 µs in the separate relay probe, excluding COMMIT. Each implementation now uses one exchange per inventory row, one for remaining writes and one for COMMIT at every tested size.

### Direct results with eight buyers

Each row compares the revised SDK with the indicated baseline. Percentages are medians of paired round ratios. Lower p99 and fewer bytes are better. Trips count PostgreSQL exchanges on the old and revised SDKs. EF Core uses a tracked domain model. Raw Npgsql uses conditional updates. Both reproduce the durable effects and omit the SDK execution history.

**Shared final SKU**

| Locks | Trips | Rate vs old | p99 vs old | Bytes vs old | Rate vs EF | p99 vs EF | Bytes vs EF | Rate vs Npgsql |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 4 → 4 | −2.3% | +2.6% | 0.0% | +5.2% | +4.9% | −64.9% | −21.1% |
| 5 | 8 → 7 | +13.2% | −14.1% | −1.6% | +13.7% | −6.3% | −68.2% | −22.5% |
| 6 | 9 → 8 | +22.3% | −20.4% | −1.3% | +18.1% | −6.6% | −68.2% | −22.4% |
| 7 | 10 → 9 | +34.0% | −25.5% | −1.2% | +19.9% | −6.0% | −68.3% | −23.6% |
| 8 | 11 → 10 | +39.8% | −31.2% | −1.0% | +27.7% | −8.7% | −69.9% | −23.9% |
| 9 | 13 → 11 | +53.4% | −36.0% | −1.9% | +28.8% | −12.8% | −69.8% | −23.8% |
| 10 | 12 → 12 | −2.1% | +1.1% | 0.0% | +29.2% | −10.1% | −69.7% | −25.1% |

At nine locks median orders/s were 1,404 on the previous SDK, 2,163 on the revised SDK, 1,674 on EF Core and 2,839 on Npgsql in the revised runs. Cohesive went from 15.8% behind EF Core to 28.8% ahead and led in all 48 revised rounds. Nine locks now deliver 6.2% more throughput than ten.

**Disjoint inventory**

| Locks | Trips | Rate vs old | p99 vs old | Bytes vs old | Rate vs EF | p99 vs EF | Bytes vs EF | Rate vs Npgsql |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 4 → 4 | −3.3% | +7.3% | 0.0% | +6.9% | −13.0% | −64.5% | −19.3% |
| 5 | 8 → 7 | +7.6% | −6.0% | −1.8% | +9.4% | −14.5% | −68.1% | −21.2% |
| 6 | 9 → 8 | +9.7% | −4.0% | −1.5% | +9.7% | −11.8% | −68.1% | −22.4% |
| 7 | 10 → 9 | +11.1% | −5.1% | −1.4% | +8.9% | −6.1% | −68.2% | −22.8% |
| 8 | 11 → 10 | +11.1% | −10.8% | −1.2% | +9.9% | −14.7% | −69.8% | −23.5% |
| 9 | 13 → 11 | +17.6% | −6.1% | −2.2% | +9.8% | −7.1% | −69.7% | −23.3% |
| 10 | 12 → 12 | 0.0% | +1.1% | 0.0% | +10.9% | −14.0% | −69.6% | −22.9% |

Two and ten locks already used one write exchange. Neither shows a consistent gain. At two disjoint locks SDK p99 rose 7.3% and EF Core p99 rose 8.0%. The data cannot isolate a planner effect at those control sizes. At nine disjoint locks all four pairs improved throughput, while p99 improved in three.

### Method and replay

[SDK #1137](https://github.com/cohesivesystems/cohesive/pull/1137) changes how the PostgreSQL adapter selects candidate batch starts at registration. It follows each direct transition chain from the head. Node IDs, reducer execution order, the 16-creation limit, transaction fences and evidence contracts are unchanged. The SDK regression covers 18 creations, including conflicts on either side of the boundary, against sequential execution.

- Four pairs of fresh Linux/PostgreSQL processes use the [baseline](https://github.com/cohesivesystems/cohesive/commit/9af087cd2552649f43fffdf0fa8d4f9109017b36) and [revised](https://github.com/cohesivesystems/cohesive/commit/d5690cfb6b07e415eb9827c2c8f4079b54572dda) SDK pins. Each pair runs in the opposite order from the previous pair. Both client directories use the same baseline driver. Only `Cohesive.Adapters.Postgres.dll` changes. EF Core and raw Npgsql run again in every process.
- The driver and workload are identical to the original width sweep. Each trial has two warmups and twelve measured rounds per case, balanced over all six implementation permutations. The eight trials cover **516,096 timed placements** plus 5,376 separately profiled orders. The first width sweep is excluded from this comparison.
- Ratios against EF Core or Npgsql pair arms within a round on the revised build. Changes against the old SDK match the same trial index, round, inventory layout and basket size across separate processes. The [comparison](width/planner.json) reports control drift and individual trial ratios. Compare small changes with that variability.
- Replay checks the build manifests, database and runtime images, launch order, rollback and trace preflights, clocks and PostgreSQL command responses. Every direct batch must reconcile exact balances, versions, reservations, headers and outbox rows. The relay records warmed exchanges only after direct timings finish.

[Baseline results](width/before/validated/summary.json) · [Revised results](width/after/validated/summary.json) · [Matched ratios](width/planner.json)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study width-planner
python3 -m unittest tests.test_order_placement -k test_planner
```

For a fresh collection, add `--sdk /path/to/cohesive --work /new/scratch/directory` to the first command. The checkout must contain both commits.

## Earlier five-to-ten-lock baseline on 9af087cd

**Nine items cost Cohesive more than ten.** When eight buyers competed for the last SKU, nine-item throughput was 30.4% lower than ten-item throughput in paired rounds. At nine locks Cohesive trailed EF Core by 16.4% on throughput and its p99 was 38.2% higher. At ten locks Cohesive led by 31.6% on throughput and its p99 was 19.3% lower. All three trials showed the reversal. Raw Npgsql had the highest median throughput at every size.

### Where the extra exchanges come from

All 2,016 separately profiled orders had the same round-trip count within each size and implementation. Each of the first N exchanges acquires one inventory lock. Cohesive sends each earlier update with the next locking read. EF Core locks each row before saving changes. Npgsql uses a conditional update per row. After these N exchanges the implementations issue the remaining writes and commit.

| Locks | Cohesive trips | EF Core trips | Npgsql trips | Cohesive creation group sizes | Cohesive write exchanges after locking |
|---:|---:|---:|---:|---|---:|
| 2 | 4 | 4 | 4 | 4 | 1 |
| 5 | 8 | 7 | 7 | 5 + 2 | 2 |
| 6 | 9 | 8 | 8 | 4 + 4 | 2 |
| 7 | 10 | 9 | 9 | 3 + 6 | 2 |
| 8 | 11 | 10 | 10 | 2 + 8 | 2 |
| 9 | 13 | 11 | 11 | 1 + 10 | 3 |
| 10 | 12 | 12 | 12 | 12 | 1 |

The compiled definition [sorts node IDs as text](https://github.com/cohesivesystems/cohesive/blob/9af087cd2552649f43fffdf0fa8d4f9109017b36/src/Cohesive.Processes/IR/ProcessDefinition.cs). The [PostgreSQL batch planner](https://github.com/cohesivesystems/cohesive/blob/9af087cd2552649f43fffdf0fa8d4f9109017b36/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicCreationBatch.cs#L43-L79) visits nodes in that order and claims consecutive unassigned creations. Execution still follows the process edges. The archived preflights include both orders.

At nine locks, the header is transition 9, the reservations are 10–18 and the outbox event is 19. Transition 10 sorts before 9, so the planner claims the ten trailing creations first. The header is left alone. The wire data shows three distinct replies before COMMIT, one each for the last stock update, the header insert and the remaining creation batch. At ten locks the header is transition 10, so all twelve creations travel with the final update in a single exchange.

The relay observed median post-lock write times of **337 µs at nine locks and 187 µs at ten**, excluding COMMIT. This identifies a concrete cost while the shared row is locked. The size comparison also changes the work per order. A same-size comparison with a revised planner would isolate its contribution to throughput and p99.

### Direct results

Each percentage compares Cohesive with the named implementation. Lower p99 and fewer allocated bytes per order are better.

**Shared last SKU**

| Locks | SDK orders/s | EF orders/s | Npgsql orders/s | Rate vs EF | p99 vs EF | Bytes vs EF | Rate vs Npgsql |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 2,837 | 2,656 | 3,494 | +7.0% | +6.4% | −64.9% | −21.3% |
| 5 | 1,865 | 1,950 | 2,803 | −0.7% | +13.7% | −67.7% | −32.9% |
| 6 | 1,658 | 1,701 | 2,742 | −4.0% | +15.7% | −67.8% | −39.7% |
| 7 | 1,513 | 1,580 | 2,648 | −4.2% | +19.0% | −68.0% | −43.2% |
| 8 | 1,404 | 1,489 | 2,532 | −6.8% | +20.8% | −69.6% | −45.1% |
| 9 | 1,142 | 1,422 | 2,333 | −16.4% | +38.2% | −69.3% | −49.9% |
| 10 | 1,656 | 1,241 | 2,175 | +31.6% | −19.3% | −69.7% | −25.7% |

Cohesive beat EF Core on throughput in 2/36 rounds at nine locks and 33/36 at ten. The corresponding p99 wins were 3/36 and 32/36.

**Disjoint inventory**

| Locks | SDK orders/s | EF orders/s | Npgsql orders/s | Rate vs EF | p99 vs EF | Bytes vs EF | Rate vs Npgsql |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 7,482 | 6,659 | 9,389 | +13.5% | −10.3% | −64.6% | −18.3% |
| 5 | 4,579 | 4,344 | 6,227 | +5.3% | −8.6% | −67.5% | −27.8% |
| 6 | 3,889 | 3,967 | 5,620 | +1.1% | −0.7% | −67.6% | −29.4% |
| 7 | 3,599 | 3,455 | 5,355 | +0.7% | −5.5% | −67.8% | −30.4% |
| 8 | 3,296 | 3,292 | 4,846 | +0.1% | −3.6% | −69.4% | −32.6% |
| 9 | 2,800 | 3,053 | 4,570 | −6.9% | +2.1% | −69.1% | −36.4% |
| 10 | 3,135 | 2,654 | 4,278 | +13.3% | −11.9% | −69.6% | −25.3% |

### Workload and measurement

Each basket requests one unit of each earlier SKU and two units of the final SKU. Each wave submits eight orders together, then waits for every reply. In the disjoint case all keys are private. In the shared case the buyers compete for the same last row, which has exactly 16 units. Every timed order should commit. The driver constructs the inputs before timing and verifies stock, both versions, tenant isolation, order headers, all reservation lines and one outbox event per order afterward.

Each implementation also has to reject an order with an empty final SKU and leave every previous row unchanged. The SDK checks the successful trace against the actual transition sequence. Its timed path retains the execution evidence and checks the operation count and terminal result. EF Core uses tracked entities, a locking read per SKU and one save. Raw Npgsql uses conditional updates followed by one command containing the inserts. Both conventional implementations match the durable effects and omit the SDK execution history.

Three fresh native Linux/PostgreSQL trials run 2 warmups and 12 measured rounds per case. Each 128-order batch connects directly to PostgreSQL. Each case sees all six permutations of implementation order twice per trial. The 36 matched rounds per case cover **193,536 timed placements** in total. Percent differences use medians of within-round ratios. Absolute rates use independent medians.

After timing, the driver runs a separate sequential diagnostic with a warmed one-connection pool, eight warmups and 32 profiled orders per size, implementation and trial. A loopback relay groups traffic by direction changes, parses PostgreSQL message lengths and checks command completions and ReadyForQuery counts. The pool reset and BEGIN travel with the first lock. COMMIT counts as one exchange. The relay records command tags and clocks only. Its durations include forwarding and scheduling overhead, so only direct runs support throughput and latency comparisons.

### Evidence and replay

[Combined results](width/validated/summary.json) · [Inputs and digests](width/validated/inputs.json) · [SDK processes](width/Processes.cs) · [Three implementations](width/Baskets.cs) · [Native driver](width/RunPairs.cs) · [Exchange probe](width/ExchangeProbe.cs)

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study width
python3 -m unittest tests.test_order_placement -k basket_width
```

To collect again, add `--sdk /path/to/cohesive --work /new/scratch/directory` to the first command. The archive pins SDK 9af087cd. The preliminary two-, five- and ten-lock runs informed the full sweep and are excluded from the results.

## Mixed quantities under inventory contention

**More completed orders can still mean fewer units delivered.** With eight shared units in stock, switching from uniform to mixed quantities increased Cohesive’s median paired orders/s by 2.1% and reduced shared units/s by 4.5%. EF Core and raw Npgsql showed the same direction. All three implementations accepted smaller orders more often.

### Demand and fulfillment

Eight buyers each request one private item and some units of the same popular SKU. In the uniform case, all eight request two shared units. In the mixed case, four request one and four request three. Both cases demand 16 shared units. Each wave starts with a fresh SKU and either 16 or eight available units. Buyers lock private inventory first, so a failed second debit must roll back the private debit too. Buyers wait for the whole wave to finish before starting the next one.

All full-stock orders succeeded. Uniform requests with limited stock filled exactly four orders per wave, using all eight units. The following counts cover **1,152 mixed waves with limited stock per implementation**.

| Implementation | One-unit orders filled | Three-unit orders filled | Shared units delivered | Units left |
|---|---:|---:|---:|---:|
| Cohesive | 2,772/4,608 (60.2%) | 2,070/4,608 (44.9%) | 8,982/9,216 | 234 |
| EF Core | 2,776/4,608 (60.2%) | 2,068/4,608 (44.9%) | 8,980/9,216 | 236 |
| Raw Npgsql | 2,794/4,608 (60.6%) | 2,059/4,608 (44.7%) | 8,971/9,216 | 245 |

When four one-unit orders and one three-unit order win, the remaining unit cannot satisfy any of the outstanding three-unit requests. A separate preflight starts with four units and requests three, three and one in sequence. Every implementation accepted the first order, rejected the second and committed the last. The verifier checks that each rejected request exceeds the final balance for its SKU. Concurrent lock acquisition can change which orders commit.

### Paired performance

Each entry is the median within-round percentage difference for Cohesive relative to the indicated implementation. Units/s counts the popular SKU only. Orders/s counts committed baskets. Allocation and p99 cover all attempts.

| Quantity and stock | Orders/s vs EF | Units/s vs EF | Bytes vs EF | p99 vs EF | Units/s vs Npgsql |
|---|---:|---:|---:|---:|---:|
| Uniform, full | +3.3% | +3.3% | −63.8% | +2.6% | −23.4% |
| Mixed, full | +6.1% | +6.1% | −63.8% | −1.5% | −23.8% |
| Uniform, limited | +3.2% | +3.2% | −52.6% | +1.8% | −24.4% |
| Mixed, limited | +4.3% | +2.5% | −53.2% | −0.6% | −23.3% |

With mixed quantities and limited stock, Cohesive beat EF Core in 42/72 rounds on units/s, 37/72 on p99 and 72/72 on allocation. Trial medians for units/s ranged from −5.3% to +19.6% relative to EF. The allocation advantage was consistent. The timing differences were less conclusive. Raw Npgsql won 64/72 rounds on units/s and used about a quarter of Cohesive’s bytes per attempt.

### Evidence and replay

[Combined report](quantity/combined.json) · [Forward](quantity/validated/summary.json) · [Reverse](quantity/reverse/validated/summary.json) · [SDK 9af087cd](https://github.com/cohesivesystems/cohesive/commit/9af087cd2552649f43fffdf0fa8d4f9109017b36)

Six fresh Linux/PostgreSQL trials ran two warmups and twelve measured rounds per case. They rotated buyer starts, quantity assignments, cases and implementations. The second three trials reversed implementation order. Across 110,592 attempts, 83,659 committed and 26,933 were rejected. The native checks cover exact inventory quantities, versions per successful debit, headers, reservations, outbox, tenant isolation, rollback and deadlock recovery. Conventional implementations match durable effects and omit SDK execution history. The SDK uses ordered primary-key writes. The existing SDK supports the workload without changes.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in quantity quantity-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement -k quantity
```

## Does basket order determine who gets stock?

**Shuffling each buyer’s route had the largest effect.** On the fixed route with immediate resubmission, 119 of 288 Cohesive buyers got nothing and 123 got all 16 orders. With shuffled routes, every buyer won at least once on all three implementations, even without pauses. Pauses alone reduced the number of buyers who got nothing but left a wide spread.

Each cell shows **buyers with no wins out of 288** and the **mean distance from eight wins**. For example, 1.19 means buyers finished 1.19 orders away from an even share on average, counting both surpluses and shortfalls.

| Basket order | Pause after each response | Cohesive | EF Core | Raw Npgsql |
|---|---|---:|---:|---:|
| Fixed | None | 119 · 7.24 | 110 · 7.00 | 110 · 7.17 |
| Fixed | 0.5–2 s | 17 · 4.84 | 24 · 4.86 | 27 · 4.94 |
| Shuffled | None | 0 · 0.87 | 0 · 0.78 | 0 · 0.78 |
| Shuffled | 0.5–2 s | 0 · 1.19 | 0 · 1.19 | 0 · 1.19 |

With the same fixed route, a buyer who moves ahead tends to reach the next scarce SKU first too. Shuffling changes which SKU each buyer reaches early. With shuffled routes and uniform random pauses, **all three implementations awarded the same 2,304 orders to the same buyers**. Buyers won 4–12 orders each. The median observed pause was about 1.24 s.

To separate the arrival pattern from database execution, replay ranks buyers for each SKU using only the route and the cumulative planned pauses, assigning zero time to each purchase. It drops SKUs tied at the fourth-place cutoff. This predicted all 2,304 winners in the shuffled, paced case and 2,157 of 2,160 eligible Cohesive wins on the fixed, paced route. The first fixed basket starts with an eight-way tie in every group.

### What if some buyers are consistently slower?

In a separate sensitivity trial, each of the eight buyers kept a different pace throughout the session. We added 0 to 5.25 s in 0.75 s steps to the same 0.5–2 s draws and rotated these offsets across buyers. The median observed pause was 3.87 s.

| Planned pause range | Mean wins out of 16, all three implementations |
|---|---:|
| 0.50–2.00 s | 14.50 |
| 1.25–2.75 s | 13.00 |
| 2.00–3.50 s | 10.25 |
| 2.75–4.25 s | 7.00 |
| 3.50–5.00 s | 5.92 |
| 4.25–5.75 s | 4.83 |
| 5.00–6.50 s | 4.67 |
| 5.75–7.25 s | 3.83 |

Every buyer won at least three orders. **Persistent speed differences still mattered.** All three implementations agreed on all 768 placements, and the planned arrivals predicted every winner. Each row represents 12 buyer runs. This single trial illustrates a possible bias under first-come allocation. Shuffled routes offer no guarantee of an equal share.

### How the comparison works

Each group of eight buyers competes for four units of each of 16 shared SKUs. Each buyer attempts each basket once, always locking its private SKU before the shared one. Shuffling changes the sequence of baskets, keeping the two locks within each basket in the same order. Every group must have exactly 64 successes and 64 rejections.

The native Linux/PostgreSQL driver runs 12 groups per case with disjoint inventory, 200 ms between launches and a shared eight-connection pool. It rotates the starting buyer, keeps one request outstanding per buyer and waits for that buyer’s response before starting the next pause. Faster buyers can move on while others are still deciding. The first request has no pause. The client records actual start and completion times separately from the planned delays.

The main comparison rotates implementation order across three fresh trials, with two immediate warmups per implementation per trial. Each buyer gets an independent Fisher–Yates permutation in the shuffled cases. Separate deterministic draws give the same routes across implementations and the same pauses across both paced cases. The mixed-pace check reuses the first trial’s shuffled routes and draws in one additional fresh trial. These are synthetic scenarios for repeat purchases. They measure how stock is distributed under a specified arrival pattern. They do not estimate customer behavior, database lock grant order or peak throughput.

### Evidence and replay

[Main comparison](flow/fairness/validated/summary.json) · [Mixed pace](flow/tempo/validated/summary.json) · [SDK 9af087cd](https://github.com/cohesivesystems/cohesive/commit/9af087cd2552649f43fffdf0fa8d4f9109017b36)

The two studies check 59,904 attempts, split evenly between placements and rejections. Replay reconstructs the routes, pauses, launch order, basket keys and winners from the archived inputs and clocks. The native driver checks exact stock, revisions, orders, reservations, outbox rows and tenant isolation. It retains the rollback, deadlock recovery and SDK evidence checks. EF Core and raw Npgsql match durable effects and omit SDK execution history.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in fairness fairness-tempo; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
```

## When buyers start their next order immediately

With four units for eight buyers per shared SKU, **Cohesive committed 2.28× as many orders per second** when buyers could move on independently. It won all 72 paired rounds against synchronized waves. Overlapping work on different keys also changed who got the inventory. In 239 of 576 buyer runs, a buyer placed none of its 16 orders, compared with two such runs under the wave barrier.

### Design

[SDK 9af087cd](https://github.com/cohesivesystems/cohesive/commit/9af087cd2552649f43fffdf0fa8d4f9109017b36) runs unchanged. Each buyer visits the same 16 shared SKUs in order, locking a private SKU first on every request. In waves, all eight buyers wait for the slowest response before moving to the next shared SKU. In the closed loop each buyer starts its next request as soon as its own response arrives. The median number of overlapping group boundaries was 15 of 15 for every closed-loop arm and zero for waves.

Each 128-attempt batch commits 64 orders. Even stock supplies four units per shared SKU. Clustered stock alternates four full SKUs and four empty ones, twice. Both fixtures reset the same tables, seed private stock and update the same shared rows before timing. Clustered rejections occur on the second lock and must undo the private debit. The closed loop models eight clients without think time. It allows contention to move between keys and does not impose a fixed external arrival rate.

### Committed throughput and per-attempt costs

| Schedule and stock | SDK orders/s | EF Core orders/s | Npgsql orders/s | SDK throughput vs EF | SDK p99 vs EF | SDK bytes vs EF |
|---|---:|---:|---:|---:|---:|---:|
| Waves, even | 1,259 | 1,132 | 1,822 | +6.6% | +3.7% | −53.9% |
| Waves, clustered | 1,410 | 1,198 | 2,036 | +5.7% | −1.3% | −55.3% |
| Closed loop, even | 3,023 | 2,768 | 3,868 | +6.0% | −0.7% | −55.1% |
| Closed loop, clustered | 3,191 | 3,066 | 4,087 | +3.0% | −2.5% | −54.9% |

Rates are independent medians. Changes are medians of ratios within each round. The SDK uses ordered primary-key writes. The second SDK arm retains the single-statement final write. EF Core and Npgsql match database effects and omit the SDK execution history. Closed-loop SDK throughput was 21.0% below raw Npgsql with even stock and 19.5% below with clustered stock. SDK p99 beat EF in only 37/72 and 40/72 rounds respectively.

**Stockout clustering increased closed-loop SDK p99 by 56.8%** against even stock. P99 increased in 69/72 rounds even as throughput rose 6.5%. Median successful latency rose 7.0% and median rejection latency fell 57.5%. In the clustered case every buyer gets eight wins by construction, while requests for full SKUs serialize eight successful writes.

### Who gets the stock?

Each buyer run covers one client in one timed batch. With evenly distributed stock, earlier requests tended to keep winning across successive groups. Client timestamps measure request starts. The study does not observe PostgreSQL lock grant order.

| Implementation | No wins in waves | No wins in closed loop | All 16 wins in closed loop | Closed-loop orders won by the first four starters |
|---|---:|---:|---:|---:|
| Ordered Cohesive | 2 | 239 | 246 | 96.7% |
| Prior Cohesive | 2 | 248 | 252 | 97.0% |
| EF Core | 6 | 215 | 233 | 96.7% |
| Npgsql | 1 | 214 | 236 | 95.7% |

Counts use 576 buyer runs per arm and schedule. The last column ranks starts independently for each shared SKU, with lane order breaking timestamp ties. This pattern depends on the fixed key order and immediate resubmission. It cannot establish starvation for customers with random baskets or think time.

### Replay

The [combined report](flow/combined.json) pools the [forward](flow/forward/validated/summary.json) and [reverse](flow/reverse/validated/summary.json) rotations. Six fresh Linux/PostgreSQL 17.10 trials each use two warmup rounds and twelve measured rounds per case, for 147,456 verified attempts. The verifier checks buyer timelines, per-SKU placement counts, stock and revisions, exact successful rows, rollback, tenant isolation, trace and deadlock preflights. Histogram index i counts buyers with i wins.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in flow flow-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement -k traffic
```

For a fresh collection, add `--sdk /path/to/cohesive --work /new/path` for each rotation using a distinct work directory outside the probe.

## Ordered writes and the stockout tail

[SDK eae0ad17](https://github.com/cohesivesystems/cohesive/pull/1123) adds an opt-in `PipelinedPrimaryKeyWrites` mode. With four units for eight buyers and the popular SKU locked last, ordered writes reduced p99 by **9.3%** against the previous mode in the same build. They won 96/144 rounds and all 12 trial medians. Committed throughput rose **6.4%** and bytes per attempt fell **0.5%**. Against EF Core p99 was 1.4% lower (76/144 wins), throughput was 2.5% higher and allocation was 53.5% lower. The p99 results against EF are consistent with parity on this workload.

### Why rejected buyers waited

The [original two rotations](scarcity/tail/baseline.json) at b84837b1 put Cohesive 11.2% above EF Core at p99 when eight buyers competed for four units and locked the popular SKU last. With 128 attempts per round, nearest-rank p99 is the second slowest. **70 of 72 SDK p99 requests were rejections**. In 55 rounds the selected request came from the first wave after truncation. Measuring just the remaining 120 attempts reduced the gap to 4.1%. The headline score includes every attempt.

A rejected buyer waits behind four successful buyers. The first wave after a reset has to replan the winners’ final writes while each holds the shared lock. In the [original PostgreSQL profile](scarcity/tail/tail-plans/validated/summary.json), planning that dependent statement cost 83.5 µs per first-wave winner against 17.1 µs for EF's save commands. The paired planning difference was +66.5 µs. Execution saved 25.0 µs, leaving a paired total of +40.5 µs per winner. Planning in subsequent waves cost 6.0 µs against 1.6 µs. The SDK already sent the private update with the second lock. EF sends both updates in its final save.

### Change and checks

The new mode sends the fenced update and four simple inserts as separately planned statements in one Npgsql batch. Each creation has its own confirmation. A direct primary-key conflict identifies the exact completed prefix, including which reservation failed. The SDK still authorizes every transition, delays previews after stockout, retains the execution trace and rolls back the entire transaction on rejection. Under Read Committed each statement can see a fresh snapshot. Use the existing mode if the writes must share one. The new mode reserves PostgreSQL error 2201X on the first statement for a lost update fence.

The [first prototype](scarcity/tail/direct/validated/summary.json) used a test-only count guard and aggregate affected rows. Its results describe a feasibility experiment. It lacked production conflict attribution. The published SDK uses per-insert confirmations and stops the batch on a missed update. A sequence-based test catches insert attempts even if rollback removes the rows.

The [matched PostgreSQL counters](scarcity/tail/ordered-plans/validated/summary.json) measured 36.9 µs of first-wave planning per winner with ordered writes, 84.0 µs with the previous mode and 17.5 µs with EF. Against the previous mode, planning fell 45.5 µs and execution rose 18.2 µs. The paired total fell **26.9 µs per winner**. The remaining first-wave database gap to EF was 12.1 µs, down from 38.8 µs in the same rounds. Later waves saved 3.2 µs of planning and 6.4 µs of execution per winner versus the previous mode. Each change is the median of the corresponding paired differences. These counters exclude client scheduling, network time and commit.

### Native comparison

| Units and popular lock | p99 vs previous | Throughput vs previous | Bytes vs previous | p99 vs EF | Throughput vs EF | Bytes vs EF |
|---|---:|---:|---:|---:|---:|---:|
| Eight, first | −11.4% | +6.3% | −0.8% | −1.5% | +4.6% | −64.5% |
| Eight, last | −8.4% | +3.8% | −0.8% | −0.8% | +4.8% | −64.3% |
| Four, first | −6.8% | +4.6% | −0.5% | +1.7% | +2.2% | −56.7% |
| Four, last | −9.3% | +6.4% | −0.5% | −1.4% | +2.5% | −53.5% |

At four units with the popular SKU last, the new mode used a median 25,654 bytes/attempt against 25,766 for the previous mode, 55,159 for EF and 5,883 for Npgsql. Raw Npgsql still led the SDK by a wide margin. Cohesive had 23.1% lower throughput and 22.4% higher p99 against it.

Each cell below shows the trial's paired p99 change against the **previous SDK / EF Core**. Other Docker workloads were active during part of collection. SDK trial medians ranged from 618 to 2,174 committed orders/s. We retained every trial. The sign against EF varies, while the direction against the previous SDK is consistent.

| Four units, popular lock last | Trial 1 | Trial 2 | Trial 3 |
|---|---:|---:|---:|
| Forward | −16.1% / −22.2% | −0.5% / +1.3% | −11.6% / +1.2% |
| Reverse | −1.0% / +5.0% | −14.5% / −4.2% | −16.7% / −3.2% |
| Reverse repeat | −4.1% / +1.3% | −13.1% / −6.2% | −14.1% / −3.3% |
| Forward repeat | −5.0% / −2.9% | −8.7% / +1.6% | −4.0% / −7.6% |

The [combined results](scarcity/tail/combined.json) cover 294,912 checked attempts across 12 Linux/PostgreSQL 17.10 trials. Forward and reverse rotations each use three fresh processes and databases, then repeat in reverse collection order with matching assemblies. Each trial includes all four cases, 12 timed rounds per case and four arms. The raw `sdk` arm uses ordered writes and `batched` uses the preceding `PipelinedLockedUpdates` mode on the same unmodified SDK build. EF Core and raw Npgsql match durable outcomes and omit SDK execution history.

Throughput counts commits. P99, CPU and allocation include rejections. Changes use median ratios within paired rounds. The driver verifies each wave, including the stock, revisions, header, reservation pair, outbox and other tenant. The profiles sample PostgreSQL after eight and 128 attempts, so their timings stay out of the throughput and latency comparison.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in stock-counters stock-prototype stock-ordered stock-ordered-reverse \
             stock-ordered-counters stock-repeat-reverse stock-repeat; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement -k stockout
```

Use the collection flags described below with the matching original build for each repeat.

## Speculative work on rejected orders

[SDK b84837b1](https://github.com/cohesivesystems/cohesive/pull/1123) keeps the pipelined private debit and second lock. When the second debit rejects and ends the path, the bound batch delays speculative creation work until a later debit succeeds. This hint is shared across SKUs in that binding. It can be stale or wrong under concurrency. Authorization, locking, evaluation of reached transitions and transaction outcomes still depend on the current request.

### Where the bytes went

The [original profile](scarcity/speculation/initial/validated/summary.json) on a828e7d4 caught four discarded candidate creations on each of 2,304 rejections with limited stock and the popular lock last. The median preview allocated **6,728 bytes**. The largest contributor was deciding the four creation transitions (4,784 bytes, 71%), followed by state projection (1,152), argument construction (504) and local validation (288). These counters bracket synchronous code on the executing thread. They cover the preview only. Total allocation comes from separate runs without these counters.

At 50% rejection, discarded work accounted for 3,365 bytes per attempt, roughly half the original 6,366-byte difference between lock orders. The first private debit, its rollback and evidence still matter. A rejection on the first lock never reached preview.

In the [matched profile](scarcity/speculation/profile/validated/summary.json), the adaptive policy discarded 1,099 previews versus 2,304 with eager evaluation. Mean discarded bytes fell from 3,365 to 1,605 per attempt. It also prepared only 483 of 2,304 winning requests early, versus 2,302 in the control. Both arms evaluated exactly four creations per winner. This tradeoff depends on how stockouts cluster. Buyers in a fresh wave can inherit the previous wave's last rejection.

### Native results

With four units for eight buyers and the popular SKU locked last, **allocation fell 5.8% per attempt** (27,561 to 25,979 bytes), with savings in all 144 paired rounds. Committed throughput held steady (+0.36%, 76/144 wins, trial medians −2.5% to +2.8%). CPU fell 1.3% and p99 fell 2.3% (81/144 wins). Successful-order p50 rose 1.4% and rejection p50 rose 0.1%. The other three cases stayed within 0.4% on throughput and 0.1% on allocation.

With the unmodified SDK, four units and the popular lock last, Cohesive committed **15.0% more orders/s** than with the popular lock first. Overall p99 was 11.5% lower and allocations were still 22.3% higher. Against the batched SDK at the same lock order, throughput was 6.4% higher and allocations were 3.6% higher.

| Stock and popular lock | SDK orders/s | EF Core orders/s | Npgsql orders/s | SDK bytes/attempt | SDK throughput vs EF | p99 vs EF | Bytes vs EF |
|---|---:|---:|---:|---:|---:|---:|---:|
| Eight units, first | 2,184 | 2,217 | 3,133 | 29,539 | −0.8% | +8.4% | −64.2% |
| Eight units, last | 2,609 | 2,545 | 3,625 | 29,675 | +0.6% | +11.2% | −64.1% |
| Four units, first | 1,605 | 1,626 | 2,235 | 21,197 | −2.5% | +11.9% | −56.5% |
| Four units, last | 1,811 | 1,778 | 2,405 | 25,928 | −3.6% | +11.2% | −53.1% |

For the last row the ratio of independent medians reverses the paired throughput result. Cohesive won 27/72 rounds against EF Core. Against raw Npgsql it committed 25.7% fewer orders/s and allocated 4.41× as much. The conventional arms match database effects and omit the SDK process history.

The [matched comparison](scarcity/speculation/matched.json) switches the preview policy only between fully drained batches in a test build. Both SDK arms pipeline the same commands. The raw `batched` slot holds the eager policy (`Always`) in the matched runs. In the [unmodified SDK runs](scarcity/speculation/native.json) it holds the original batched reader. The allocation profiles are separate and excluded from performance results. Rates are independent medians, and changes are medians of paired round ratios. Throughput counts commits. CPU, p99 and bytes include all attempts.

Each study uses the four stock and lock-order cases and the per-wave, rollback and deadlock checks below. The two profiles cover 147,456 attempts, the matched comparison covers 294,912 across both rotations and their same-binary repeats, and the unmodified SDK covers 147,456 across both rotations. Each rotation has three PostgreSQL 17.10 trials on Linux.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in spec-initial spec-profile spec-matched spec-matched-reverse \
             spec-repeat-reverse spec-repeat spec-native spec-native-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement -k preview
```

To collect, add `--sdk /path/to/cohesive --work /new/path` for each original study. For repeats, `--reuse /original/work --work /new/path` requires assemblies matching the corresponding archived matched build. Replay checks the source and binary hashes, fresh trial identities, counter consistency and outcomes.

## Two-item orders when stock runs out

[SDK a828e7d4](https://github.com/cohesivesystems/cohesive/commit/a828e7d4d6d0eb159d88c02bde425d7e755e1ef5) runs unchanged. Eight buyers each request one unit of the same popular SKU and one unit of a private SKU. With four units available, exactly four buyers must place orders. With eight units, all eight must succeed. Either SKU can be locked first. This tests rejection before a private debit as well as rollback after a private debit.

**With four units, locking the popular SKU last increased Cohesive's committed throughput by 17.5% but increased allocated bytes per attempt by 30.1%.** The throughput gain appeared in all six trial medians and 68/72 paired rounds. P99 fell 10.3%. Median latency fell 14.8% for successful orders and 17.9% for rejections. With eight units, the same change raised throughput 16.7% with only 0.5% more allocation.

| Stock and popular lock | SDK orders/s | EF Core orders/s | Npgsql orders/s | SDK throughput vs EF | p99 vs EF | Bytes/attempt vs EF |
|---|---:|---:|---:|---:|---:|---:|
| Eight units, first | 2,465 | 2,513 | 3,476 | −1.7% | +8.7% | −64.3% |
| Eight units, last | 2,839 | 2,893 | 4,023 | −2.0% | +9.6% | −64.1% |
| Four units, first | 1,752 | 1,827 | 2,566 | −5.9% | +7.4% | −56.5% |
| Four units, last | 2,084 | 2,111 | 2,821 | −2.7% | +8.4% | −50.1% |

Throughput counts committed orders. In the four-unit cases the attempt rate is exactly twice the committed rate. Overall p99, application CPU and allocations include every attempt. The rates above are independent medians. Relative differences are medians of within-round ratios. The two SDK arms are pipelined and batched. EF uses domain validation and raw Npgsql uses conditional updates. Both conventional arms match durable effects and omit the SDK execution history.

### What changed on rejection

With the shared row last, a rejected buyer can have an uncommitted private debit. The SDK can also evaluate candidate creations while the second read is pending. With four units, the pipelined SDK used 27,566 B/attempt compared with 21,200 B with the shared row first. Against the batched SDK with the same last-lock order, it gained 8.5% throughput and used 10.1% more bytes. This comparison changes both pipelining and early evaluation. It cannot assign the extra bytes to either mechanism alone.

| Popular lock, four units | SDK placed p50 | EF placed p50 | SDK rejected p50 | EF rejected p50 |
|---|---:|---:|---:|---:|
| First | 1.22 ms | 1.19 ms | 1.94 ms | 1.84 ms |
| Last | 1.03 ms | 1.02 ms | 1.60 ms | 1.56 ms |

### Checks and replay

Each 128-attempt batch runs sixteen waves against distinct groups of nine inventory rows seeded before timing. There is no restock, reset or synchronization barrier inside a timed transaction. The previous hot-SKU study used the same inventory throughout a batch. Compare lock orders within this study. The first wave after truncation still contributes to p99.

The driver checks each wave's winner count and independently reconstructs stock, revisions, orders, both reservation lines, outbox entries and the untouched tenant from winning request IDs. It fails on any unexpected exception or timed deadlock. The SDK checks six operations on success and the expected rejection prefix on stockout. The existing forced deadlock, ordered retry, trace and rollback preflights remain in place.

The [forward](scarcity/forward/validated/summary.json) and [reverse](scarcity/reverse/validated/summary.json) rotations are separate builds of the same SDK commit with arm order reversed. Each uses three fresh Linux processes and PostgreSQL 17.10 databases, two warmup rounds and twelve measured rounds. The [combined report](scarcity/combined.json) covers 147,456 attempts, 110,592 committed orders and 36,864 rejections.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in scarcity scarcity-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement -k scarcity
```

To collect fresh trials add `--sdk /path/to/cohesive --work /new/directory` for each rotation with separate work directories.

## Popular SKU p99 after a fixture reset

[SDK #1112](https://github.com/cohesivesystems/cohesive/pull/1112) stays at [eb5042a3](https://github.com/cohesivesystems/cohesive/commit/eb5042a323823291e0c2a3f5352426b2a95df440). The earlier **13.9% p99 gap** to EF Core was concentrated in the first wave after a four-table `TRUNCATE`. A simpler SQL plan shifted much of its cost into execution and gave no repeatable end-to-end improvement.

### How often does the reset matter?

Each batch starts with eight buyers locking private inventory before requesting the same popular SKU. At 128 orders, nearest-rank p99 is the second slowest request. In the [original 72 rounds](popular-tail/baseline.json), that request came from the first eight orders 68 times for Cohesive and 66 times for EF. Recomputing on just the remaining 120 requests put Cohesive 2.0% below EF's p99. This sensitivity check leaves the published score intact. A separate [delete-only reset](popular-tail/delete.json) reduced the first-wave count to 7/36 for Cohesive. The p99 difference was +6.9%. Deleting rows also changes the amount of dead data in the tables.

The [paired batch-length study](popular-tail/lengths.json) uses the original reset and counts **every order**. At 1,024 orders p99 is the eleventh slowest, so the first wave alone cannot fill the tail. Both rotations alternate arm and batch order over three fresh processes each. Ratios are medians of 72 within-round comparisons, which can differ from ratios of absolute medians.

| Orders per reset | SDK p99 vs EF | SDK throughput vs EF | CPU/order vs EF | Bytes/order vs EF | SDK p99 from wave one |
|---|---:|---:|---:|---:|---:|
| 128 | +9.2% | −0.2% | −8.3% | −63.95% | 61/72 |
| 1,024 | +0.7% | −0.7% | −7.0% | −63.99% | 7/72 |

At 1,024 orders the SDK allocated 29,765 B/order and EF allocated 82,670. Cohesive won 35/72 p99 rounds. Trial medians ranged from 7.0% lower to 27.4% higher than EF, so the small pooled gap gives no reliable winner. The short-run penalty matters when plans are invalidated frequently. Neither case models a continuously running service.

### PostgreSQL planning under the shared lock

The [plan profile](popular-tail/plans/validated/summary.json) sampled PostgreSQL statement counters after eight and 128 orders. Each arm uses all eight connections. Treatments rotate between truncation, deletion and deletion followed by `DISCARD PLANS` on every connection. The delete-only treatment can inherit invalidations from the preceding arm. Restricting comparisons to the two forced invalidations helps separate planning from the effects of clearing physical storage. Sampling interrupts the batch, so no throughput claims use these runs.

For the first wave after truncation, PostgreSQL planned the SDK's final statement eight times. Planning took **109.0 µs/order** against **30.2 µs** for EF's final save. Planning was slower in all 36 rounds by a paired median of 80.5 µs, while execution was 25.1 µs faster. Together that left a paired +54.0 µs per buyer under the shared lock. With explicit plan discard the combined gap was 58.7 µs. Both arms had median planning cost of zero in later waves. The SDK sends its first update with the second locking read. EF sends both updates at save time. These counters cover the final database write, excluding client scheduling and commit.

### Why the SQL experiment was dropped

[Candidate 22117433](https://github.com/cohesivesystems/cohesive/commit/2211743361cfb29077646ad0a9dc427914d43532) removed an explicit conflict target only for tables already checked to have a single primary key and no competing unique or exclusion indexes. It also used the first possible stopping point as the source of the result query. The ordered dependencies and failed-update fence stayed in place. All 66 focused SDK tests passed with PostgreSQL.

The [matched counters](popular-tail/clocks/validated/summary.json) showed 23.0 µs less first-wave planning after truncation, offset by 19.2 µs more execution. The total paired saving was only 3.8 µs. Under explicit plan discard the total increased 0.9 µs. The delete-only arms had different plan reuse and cannot isolate this change.

The [first six trials](popular-tail/matched.json) put candidate p99 1.6% higher. The [full twelve-trial comparison](popular-tail/pooled.json) repeats both binaries in reverse collection order. Both SDK arms pipeline the locking read and overlap creation decisions. Only the final SQL strategy varies. With the shared SKU last, the candidate won 68/144 p99 rounds, with paired **+0.9% p99, +0.3% throughput and −0.02% bytes/order**. The [candidate without switches](popular-tail/candidate.json) was 6.2% behind EF on p99. Comparing that number directly with the prior 13.9% would overstate the benefit.

The new runs cover 552,960 timed orders and 69,120 diagnostic orders. The same stockout, rollback, deadlock recovery and durable-state checks apply. EF matches stored effects and omits SDK execution history. All original trials and SDK pins are preserved.

### Replay the tail investigation

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in delete plans length length-reverse forward reverse clocks repeat-reverse repeat-forward candidate candidate-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "tail-$study"
done
python3 -m unittest tests.test_order_placement -k popular_tail -k wave_lengths -k reset_plan
```

For fresh runs supply `--sdk /path/to/cohesive --work /new/directory` for each build. The repeat studies require `--reuse` with the corresponding matched build in place of `--sdk` and verify the original assembly hashes.

## Preparing four creations while the second inventory lock is pending

[SDK #1112](https://github.com/cohesivesystems/cohesive/pull/1112) at [eb5042a3](https://github.com/cohesivesystems/cohesive/commit/eb5042a323823291e0c2a3f5352426b2a95df440) improved throughput **2.6%** over deferring the same work, with the popular SKU locked last. In the separate [unmodified SDK run](popular/plain.json), Cohesive still trailed EF Core by **2.1%** on throughput and had **13.9% higher p99**. The earlier 5.6% deficit came from a different run. The controlled comparison gives the best estimate of the scheduling change.

### Where the time went

Eight buyers each lock a private SKU before competing for one shared row. In the [initial profile](popular/initial/validated/summary.json) on `d3e74a51`, the longest interval was reaching the second lock, including queueing (2.02 ms). After the second authorization callback began, the SDK spent 120.1 µs preparing the final write, 88.2 µs more than EF. The largest movable part was evaluating and validating four creations for the order, two reservations and outbox entry (58.8 µs). The difference in PostgreSQL planning and execution for the final save was 3.3 µs. EF performs part of its preparation inside SaveChanges, so the callback intervals alone cannot identify an end-to-end gap.

In `PipelinedLockedUpdates`, the SDK starts the first debit and second locking read together as before. While the read is pending, it can evaluate an immediately following batch of creations that depend only on the original process input. Candidates belong to one attempt. Authorization, version checks, writes, result publication and trace recording still follow process order. An invalid candidate defers to ordinary evaluation, so an earlier failure retains precedence. A failed attempt can discard speculative work.

The [matched profile](popular/profile/validated/summary.json) observed early evaluation on 4,606 of 4,608 SDK orders. Client preparation after reaching the second lock fell 20.5 µs against deferred evaluation. The PostgreSQL interval from shared lock grant to recorded commit fell only 1.3 µs and the next handoff took 4.7 µs longer. These are paired differences of batch means. PostgreSQL records commit before actual lock release. Handoff includes the remainder of commit and waking the next waiter. Client and server clocks have separate origins. The profiles show where work moved but do not reproduce the original EF throughput gap. Each diagnostic covers 13,824 placements and stays separate from throughput measurements.

### Matched scheduling control

Both SDK arms use the same binary and SQL. An evaluation-only switch defers creation evaluation for the `batched` arm. The [first six trials](popular/combined.json) showed a 5.0% gain in forward rotation and a 0.4% loss in reverse. Repeating with identical binaries in reverse collection order yielded gains of 3.9% and 1.3%, respectively for reverse and forward rotation. The [pooled comparison](popular/pooled.json) covers 221,184 placements. The SDK won 88/144 hot-last rounds and 11/12 trial medians.

| Lock pattern | Throughput vs deferred | p50 | p99 | App CPU/order | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Four shared pairs | +1.4% | −2.3% | −2.2% | −0.7% | −0.04% |
| Popular first | +4.1% | −4.0% | −3.9% | −1.4% | +0.01% |
| Popular last | +2.6% | −1.9% | −2.6% | +0.2% | +0.01% |

### Published SDK against EF Core and raw Npgsql

The [forward](popular/plain-forward/validated/summary.json) and [reverse](popular/plain-reverse/validated/summary.json) runs restore the original four arms from the previous study, including the non-pipelined SDK control, and apply **no SDK patches**. They cover 110,592 verified placements. EF Core and raw Npgsql match durable effects and omit SDK execution history. Rates are independent medians. Percentages are medians of 72 within-round ratios per case.

| Lock pattern | SDK orders/s | EF orders/s | Raw orders/s | SDK throughput vs EF | p99 vs EF | Bytes vs EF |
|---|---:|---:|---:|---:|---:|---:|
| Four shared pairs | 5,915 | 5,898 | 7,968 | +1.9% | +3.1% | −63.8% |
| Popular first | 2,590 | 2,614 | 3,668 | −2.7% | +12.1% | −64.1% |
| Popular last | 2,916 | 2,955 | 4,168 | −2.1% | +13.9% | −63.9% |

With the popular SKU last, Cohesive used 5.9% less app CPU and 29,802 B/order versus EF's 82,664. The previous SDK archive measured 29,649 B/order. Both matched arms pay for the new candidate storage. The matched run put the SDK 1.6% ahead of EF, while the unmodified SDK trailed EF in five of six trials. A consistent lead over EF is unproven. Raw Npgsql remains faster.

Each arm checks stockout rollback, a forced deadlock with canonical retry, both lock orders and durable state, as described below. No timed order needed a retry. SDK tests also compare sequential and pipelined evidence after two debits, including duplicate keys, rejected creation input and authorization failures.

### Replay

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in initial profile forward reverse plain-forward plain-reverse repeat-reverse repeat-forward; do
  python3 -m cohesive_evals.order_batching "$probe" --study "popular-$study"
done
python3 -m unittest tests.test_order_placement -k popular
```

For fresh collection add `--sdk /path/to/cohesive --work /new/directory` per study. The repeat recipes take `--reuse` pointing to the corresponding original matched work directory in place of `--sdk` and require identical archived binary hashes.

## Orders sharing one popular SKU

The [merged SDK](https://github.com/cohesivesystems/cohesive/commit/d3e74a51366840a2c49f66107dc308ada6ae72aa) runs unchanged in this study. Eight clients each purchase two items. The control keeps four pairs of buyers, each pair sharing both SKUs. In the other two cases every buyer needs `sku0` and one private SKU. For example, the eighth basket always contains `sku0` and `sku8`. Only the acquisition order changes between `hot-first` and `hot-last`. The order header, reservation IDs, quantities, tenant, outbox message and requested effects stay identical.

**Locking the common SKU second improved pipelined Cohesive throughput by 17.4% and reduced p99 by 12.5%.** Throughput improved in all six trial medians and 60/72 paired rounds. The improvement was 16.3% in forward rotation and 18.1% in reverse. P99 improved in 55/72 rounds. App CPU/order fell 9.6% and bytes/order rose 0.5%.

| Basket pattern | Cohesive orders/s | EF Core orders/s | Raw Npgsql orders/s | Cohesive throughput vs EF | p99 vs EF | Bytes vs EF |
|---|---:|---:|---:|---:|---:|---:|
| Four shared pairs | 5,131 | 5,040 | 6,899 | −1.2% | +4.4% | −64.0% |
| Common SKU first | 2,240 | 2,417 | 3,280 | −7.6% | +14.9% | −64.3% |
| Common SKU last | 2,626 | 2,761 | 3,776 | −5.6% | +12.6% | −64.2% |

EF Core gained 13.7% throughput and raw Npgsql gained 13.9% when the common SKU came last. The pipelined SDK still trailed EF throughput in all six trial medians with the common SKU last, despite using 9.3% less application CPU per order. The four-pair control changed direction across rotations. Treat that smaller difference cautiously.

The result is consistent with doing independent work before contending for the common row. The benchmark measures end-to-end effects and cannot separate lock waits from time holding each lock. These baskets have one shared key and a private counterpart. A general lock policy also has to handle several shared keys, conflicting orderings, authorization and transition dependencies. The SDK continues to follow the authored order.

### Safety checks and scope

Each arm first proves both orders through the actual debit callbacks. A separate stockout check makes all eight transactions hold their private row before they compete for four units of `sku0`. Exactly four must succeed. The verifier reconstructs the expected rows from the winning lanes, checks all stock balances and versions, and rejects any extra order, reservation or event. Winners are allowed to vary. The SDK driver checks all six transition results and 20 trace events for each successful stockout preflight order. The existing forced deadlock and ordered retry checks still run before timing.

Each timed batch seeds enough stock for all 128 orders and runs in waves of eight. The verifier checks every durable effect after the batch, including the other tenant's unchanged row. A rejection or deadlock fails the timed batch. This workload isolates contention among successful orders. It does not measure stockout latency.

The [forward](overlap/forward/validated/summary.json) and [reverse](overlap/reverse/validated/summary.json) rotations each use three fresh Linux processes with PostgreSQL 17.10, two warmup rounds and 12 measured rounds. The four arms are the pipelined SDK, the batched SDK without update-and-lock pipelining, EF Core and raw Npgsql. EF and raw Npgsql match durable effects and omit the SDK execution history. The [combined report](overlap/combined.json) pools 72 within-round ratios per case, covering 110,592 verified orders. Absolute rates are separate medians and need not divide to the paired ratios.

### Reproduction

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in overlap-forward overlap-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement.PlacementTests.test_overlap_rotations
```

Add `--sdk /path/to/cohesive --work /new/scratch/directory` with a separate fresh directory per rotation to collect native trials. Only the evaluation driver is patched. Historical profiles keep their original SDK revisions.

## Evaluating transition inputs after the final write

[SDK 30290601](https://github.com/cohesivesystems/cohesive/commit/30290601388092e1759814b741e26109ec86f9d8) reads a leaf expression's binding directly from an ordered token. The reducer still checks the entire list, including entries after the requested binding. Duplicate and null entries must still fail. Unordered tokens, local overrides and compound expressions use the existing index. Capability checks, field navigation, typed validation, the six transition results and commit ordering are unchanged.

### Where the time went

The [initial diagnostic](finish/initial/validated/summary.json) used SDK `96027259` with its pipelined and batched policies. In the pipelined arm, the interval from receiving the final SQL result to requesting commit took **52.9 µs/order**. The largest individual stage was evaluating and validating the three remaining transition inputs at 10.4 µs. Evaluating their subjects took another 6.3 µs. The four result observations, trace recording and final evidence snapshot took 4.2, 3.2 and 0.8 µs respectively.

The reducer was rebuilding a dictionary even to select a single input field. The [matched diagnostic](finish/profile/validated/summary.json) forces dictionary lookup for one arm while both use the same pipelined writes. These are medians of within-round differences across 36 rounds. Each diagnostic covers 9,216 ordered placements with eight clients.

| Stage | Direct selection minus index | Rounds shorter |
|---|---:|---:|
| Typed input evaluation | −0.88 µs | 30/36 |
| Subject evaluation | −1.48 µs | 31/36 |
| Combined subject and input evaluation | −2.48 µs | 30/36 |
| Full post-write interval | −3.23 µs | 24/36 |
| Combined subject and input at request p99 | −2.33 µs | 29/36 |
| Full post-write interval at request p99 | −2.06 µs | 21/36 |

For each batch, the replay selects the request at the nearest-rank p99 of total latency and follows that same request through each stage. The initial profile's median p99 request took **2.61 ms**. Just **54.7 µs** was post-write reducer work, close to the 52.9 µs batch mean. The largest interval, 2.11 ms, was outside final write, reducer and commit. That residual includes earlier lock acquisition and work after commit acknowledgement. It cannot identify a specific wait. The profile provides little evidence that finishing the execution history drives p99.

The diagnostic accumulates elapsed time between named marks in each request. It checks four observed results, all stage durations and the total against request time. The four observations include the operation that sent the final command. Only the three subsequent operations require another subject and input. Timings include instrumentation costs. Medians of paired differences need not equal differences of medians.

### Native results without stage clocks

The [forward](finish/matched/validated/summary.json) and [reverse](finish/reverse/validated/summary.json) rotations compare direct selection (`sdk`) with forced indexing (`batched`), EF Core and raw Npgsql. A [benchmark-only switch](finish/index-sdk.patch) selects the dictionary path on the same SDK build before a batch starts. It changes only once all requests and retries from the preceding batch have completed. Both SDK arms use `PipelinedLockedUpdates` and the same selective SQL. EF and raw Npgsql match the durable effects and omit the SDK execution history.

The [ordered comparison](finish/ordered.json) uses the median of 72 within-round ratios over 36,864 checked orders. It pairs the same batch size, client count, database and workload within each round. Absolute medians calculated separately across arms can give a different impression, particularly for p99.

| Ordered pairs | Direct vs indexed | Direct vs EF Core | Direct vs raw Npgsql |
|---|---:|---:|---:|
| Orders/s | +1.4% | +3.0% | −24.2% |
| p50 | −0.1% | +0.9% | +30.7% |
| p99 | −0.9% | +0.8% | +33.2% |
| Application CPU/order | −2.3% | −12.9% | +33.8% |
| Allocated bytes/order | −1.5% | −64.4% | 4.11× |

Direct selection saved about **455 bytes per order** in paired medians, allocating less in all 72 rounds. Application CPU fell in 48 rounds. Throughput improved in 39 rounds against the index and 41 against EF. The modest throughput differences do not establish a durable lead. The indexed control itself was within 0.3% of EF throughput.

**The p99 effect is inconclusive.** Against indexing, p99 rose 3.8% in forward rotation and fell 5.1% in reverse. Direct selection won 39/72 rounds. Against EF, p99 rose 3.1% in forward rotation and fell 2.5% in reverse. This run cannot establish that the previous 7.5% gap was fixed.

Across the three workloads, 110,592 timed orders completed in 127,777 attempts. Only opposed pairs deadlocked. All 17,185 confirmed deadlock aborts recovered, including three repeat victims. Disjoint throughput changed by +0.2% and +2.8% against indexing, and opposed throughput was within 0.4% in both rotations. The preflight checks run on the default path before the measured arm switch. The SDK tests independently exercise duplicate and null bindings, unordered tokens, missing fields and local overrides.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in finish-initial finish-profile finish-matched finish-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement.PlacementTests.test_leaf_rotations
```

Add `--sdk /path/to/cohesive --work /new/scratch/directory` with a separate fresh directory per study for native recollection.

## First inventory lock through commit

[SDK #1099 at 96027259](https://github.com/cohesivesystems/cohesive/commit/96027259ce2fdbfb81977ad7610cfcd7f1bdfd06) changed the final write for projected creations. On shared, canonically ordered SKU pairs it delivered **3.0% more orders/s** than the previous SQL, winning 48/72 rounds and all six trial medians. Throughput was **0.7% below EF Core** with **63.9% fewer allocated bytes/order**. Cohesive won 35/72 rounds against EF. These data do not establish a throughput lead for either implementation.

### Where time went

The [initial profile](lock-time/initial/validated/summary.json) on `3bbfbe58` excluded the wait for the first inventory lock. The largest excess over EF was **74.7 µs** between receipt of the final write and recorded commit. Cohesive reached that write earlier. The overall first-lock-to-commit excess was 18.6 µs in paired rounds. Planning and executing the final command took 59.9 µs per order, 22.7 µs more than EF's save. Application work from completing the write to requesting commit took another 50.2 µs, including checking the reducer's results and finishing the execution evidence. EF returns directly from SaveChanges to commit.

The SDK keeps the dependent write order and the revision check. For a verified primary key, only the last insert into each table can surface a unique violation. The backend must identify the exact schema, table and admitted key. Earlier inserts into a repeated table retain explicit conflict suppression. In this fixture that leaves one explicit fence on the first reservation. A successful chain needs only the last returned row. If absent, the query checks the predecessor of each possible silent conflict in reverse order. A stale inventory revision suppresses every insert. The reducer still checks the actual transition sequence before commit. A failed operation, missing result or mismatch rolls back the transaction.

The [matched profile](lock-time/profile/validated/summary.json) compares both SQL shapes with the same first-update pipeline. Each profile covers 13,824 placements in three trials. Differences are medians of paired batch means. Individual medians need not add up.

| Interval | New SQL minus counted SQL | Rounds shorter |
|---|---:|---:|
| PostgreSQL planning and execution of the final save | −24.4 µs | 34/36 |
| Final write received to recorded commit | −31.8 µs | 28/36 |
| First lock acquired to recorded commit | −7.6 µs | 18/36 |
| First row observed by client to commit acknowledgement | −16.7 µs | 19/36 |

The final save improved consistently. **Total lock occupancy remains inconclusive.** In the matched profile the final write through commit still took 45.5 µs longer than EF, with 60.0 µs of client work between completing the write and requesting commit. The database save itself was within 1.5 µs of EF. The two profiles ran at different absolute speeds, so compare arms within each profile.

The diagnostic wraps each locking read with a PostgreSQL clock sampled after the locked row is returned. Transaction-local values on the order row, `statement_timestamp()` and `pg_xact_commit_timestamp(xmin)` locate the two acquisitions, receipt of the final write and recorded commit on one clock. Recorded commit precedes final WAL flush and lock release. The independent client clock runs from the first row callback through commit acknowledgement. Neither interval measures the precise lock release instant. The server resets `pg_stat_statements` before each batch. The final save includes all EF writes and the final combined SDK command, excluding the SDK update already sent with the second lock. These measurements overlap and must not be added together.

### Native rotations without timing hooks

The [forward](lock-time/matched/validated/summary.json) and [reverse](lock-time/reverse/validated/summary.json) rotations compare four arms on Linux and PostgreSQL 17.10. The [benchmark-only control](lock-time/control-sdk.patch) gives both SDK arms the same pipeline and restores the prior SQL generator for `batched` (Counted). The `sdk` arm uses Selective. Both run the same process and retain its execution history. EF Core and raw Npgsql match the durable effects and omit that history. The [combined report](lock-time/ordered.json) pools 72 within-round ratios from 36,864 ordered placements in waves of eight, with two clients per SKU pair.

| Ordered shared pairs | Selective vs Counted | Selective vs EF Core | Selective vs raw Npgsql |
|---|---:|---:|---:|
| Orders/s | +3.0% | −0.7% | −26.1% |
| p50 | −4.4% | +3.0% | +31.3% |
| p99 | −1.9% | +7.5% | +32.0% |
| Application CPU/order | −0.3% | −11.0% | +44.2% |
| Allocated bytes/order | +0.03% | −63.9% | 4.17× |

Counted trailed EF by 3.0% in these same rounds. The earlier 4.0% was a separate run. The p99 change against Counted varied from +2.8% in forward rotation to −6.2% in reverse, with only 37/72 wins overall. Disjoint throughput improved 3.7% and 8.2% respectively. Opposed-order throughput changed by less than 1% in either direction of launch.

Across the three scenarios, 110,592 placements passed in 128,422 attempts. No ordered or disjoint requests deadlocked. All 17,830 opposed-order deadlock aborts recovered under the bounded caller retry policy. Six of those aborts occurred on retries. Each arm also checked insufficient-stock rollback, a forced deadlock, winner-only state and an ordered retry before timing.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in lock-initial lock-profile lock-matched lock-reverse; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement.PlacementTests.test_selective_orders
```

For native recollection, add `--sdk /path/to/cohesive --work /new/scratch/directory` with a fresh directory per study. The two profile recipes enable PostgreSQL commit tracking and statement statistics only in their disposable databases.

## Pipelining the first update and second lock

On [SDK #1099 at 3bbfbe58](https://github.com/cohesivesystems/cohesive/commit/3bbfbe58fdfc19d9a37627e0e1f81dcbee00fc24), the new opt-in `PipelinedLockedUpdates` policy narrowed the ordered two-item throughput gap to EF Core from **10.1% to 4.0%**. This compares both SDK policies in the same binaries. The previous policy is `LockedUpdateAndPrimaryKeyCreations`. Both produce the same six transition results.

### Isolating the extra round trip

The [paired Npgsql profile](multi-pipeline/profile/validated/summary.json) covers 18,432 orders across the four implementations. With the previous policy the first stock update ran separately before the second locking read. Together they cost **101.5 µs/order more** than EF's second locking read. The last write command cost 51.1 µs more than EF's save. The first read, including lock waits, was faster in this instrumented run. Tracing affects scheduling, so the profile locates costs and the separate uninstrumented trials measure the throughput effect.

The new policy sends the first update and the following `SELECT … FOR UPDATE` in one Npgsql batch, cutting provider dispatches from four to three. Each statement keeps its SQL and result. The middle pair took **101.9 µs less** than the same two calls sent separately. That put it within 1 µs of EF's second read in this profile. The remaining final write excess was 51.5 µs. These differences use medians of within-round differences in batch mean activity durations, including provider and scheduling time.

The reducer still supplies the actual second key. The server can request the next lock before the client checks the first update result, which is why pipelining is opt-in. The SDK checks the returned concurrency token before consuming the second result. A missing token aborts the transaction at the first operation. A deadlock on the next lock interrupts the second operation and rolls back both. The native SDK tests compare same-row and distinct-row updates, refusal, a missing second row, authorization denial and a suppressed first update.

### Throughput and latency

The [original rotation](multi-pipeline/matched/validated/summary.json) and [reverse rotation](multi-pipeline/reverse/validated/summary.json) each used three fresh Linux processes and PostgreSQL 17.10 databases. Both rotated all four implementations over 12 measured rounds per trial after two warmups. The [combined report](multi-pipeline/ordered.json) takes the median of all 72 within-round ratios on ordered shared pairs. Each batch contained 128 orders in waves of eight. Each pair of clients shared two SKUs.

| Metric | Pipeline vs previous SDK | Pipeline vs EF Core | Pipeline vs raw Npgsql |
|---|---:|---:|---:|
| Orders/s | +8.8% | −4.0% | −30.0% |
| p50 | −8.4% | +5.4% | +42.6% |
| p99 | −1.3% | +10.5% | +49.4% |
| Application CPU/order | −12.1% | −11.5% | +46.7% |
| Allocated bytes/order | −2.8% | −63.9% | 4.17× |

Throughput improved in all six trial medians and 51/72 rounds. The gain was 6.2% in the original rotation and 12.7% in reverse. **The p99 result is inconclusive.** It rose 1.3% in the first rotation and fell 5.8% in reverse, improving in 38/72 rounds. The EF Core and raw Npgsql controls match durable effects and omit the SDK execution history.

Across all three scenarios the two uninstrumented schedules verified 110,592 orders in 128,334 attempts. All stock versions, reservations, orders, outbox rows and tenant checks passed. No ordered or disjoint request deadlocked. All 17,742 opposed-order deadlock aborts recovered, including six orders that needed a second retry. As in the earlier matched study, retries are bounded caller behavior on confirmed PostgreSQL `40P01` only, with a 10 ms detection timeout.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in multi-pipeline multi-pipeline-reverse multi-pipeline-profile; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m unittest tests.test_order_placement.PlacementTests.test_ordered_pipeline_comparison
```

For native recollection, add `--sdk /path/to/cohesive --work /new/scratch/directory` using a fresh path for each study. The replay test recomputes the combined result from the two checked-in schedules.

## Batched two-item orders

[SDK #1099](https://github.com/cohesivesystems/cohesive/pull/1099) reduced the number of Npgsql commands per two-item order from **eight to four**. With ordered shared pairs, batching delivered **24.4% more orders/s** than sequential Cohesive, winning all 36 rounds. The throughput gap to EF Core measured **10.1%**, down from 28.6% for the simultaneous sequential control. The earlier 31.3% was a separate run on the merged SDK.

### What held the locks

The original SDK sent a locking read and an update twice, then four separate inserts. The creation batcher required the same input and subject on each step and distinct target tables. Here the two reservation lines have different IDs and inputs, and both target the reservation table. EF sent two locking reads and one save command containing all six writes.

The [before](multi-writes/before/validated/summary.json) and [after](multi-writes/after/validated/summary.json) profiles recorded Npgsql activities for 27,648 ordered placements on [872fb7c1](https://github.com/cohesivesystems/cohesive/commit/872fb7c19017e96eee6dd0b4f10dcf7722f6052c) and [ae983f88](https://github.com/cohesivesystems/cohesive/commit/ae983f88e13c5ec8156bcda7856c5c50bc67d398). The checker verifies each request's command sequence against [exact SQL](multi-writes/statements.json). Times below are medians of 36 paired Cohesive minus EF differences in batch mean µs/order.

| Npgsql activity | Before | After |
|---|---:|---:|
| First locking read, including waits | +308 | −8 |
| Second locking read | −47 | −26 |
| Write commands | +623 | +153 |
| Time outside those activities | +22 | −142 |

The **write calls** showed the largest excess. Lock waits also reflect the work done by the other holder. Activity durations include network and client scheduling, and the remainder includes transaction completion and process execution. Independent medians need not add up. Host speed differed between profile runs, so the comparison below uses an uninstrumented, interleaved control to isolate batching.

The primary-key mode now combines the second locked update and four independent creations in one statement. The first update still completes before the second lock request. Each insert depends on its predecessor's returned row, so a failed concurrency or identity check stops later inserts. The successful prefix identifies a conflict even when both reservations target the same table. The reducer checks each actual subject and input and retains each operation's evidence.

### Matched native results

The [matched run](multi-writes/matched/validated/summary.json) switched only the SDK write policy between the two Cohesive arms in a single binary. Three fresh native Linux processes and PostgreSQL 17.10 databases ran two warmups and 12 measured rounds each, rotating four implementations. Each batch launched 128 orders in waves of eight. Table entries are medians of per-batch metrics for four shared pairs locked consistently. Comparisons use within-round ratios, so they can differ from ratios of table entries.

| Implementation | Orders/s | p50 | p99 | App CPU µs/order | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Cohesive sequential | 3,865 | 1.55 ms | 2.90 ms | 588 | 33,284 |
| Cohesive batched | 4,845 | 1.19 ms | 2.59 ms | 390 | 30,804 |
| EF Core | 5,077 | 1.02 ms | 2.44 ms | 396 | 82,702 |
| Raw Npgsql | 7,532 | 0.77 ms | 1.68 ms | 242 | 7,171 |

Relative to sequential Cohesive, batching cut p50 by 24.6%, p99 by 9.5%, CPU by 33.4% and allocations by 7.4%. Compared with EF Core, p99 was 14.8% higher and allocations were 62.8% lower. EF and Npgsql match the durable effects and omit the SDK execution history. Disjoint pairs gained 25.6% throughput over sequential. Under opposing lock orders the gain was 3.7%, with the 10 ms deadlock detection timeout dominating.

All **55,296 orders in 64,157 attempts** passed the same database checks as the original study. No disjoint or consistently ordered transaction deadlocked. The [first collection stopped](multi-writes/aborted.txt) on an unhandled deadlock before completing a trial. The rerun [recorded repeated victims](multi-writes/retries.patch) and allowed up to three fresh, canonical retries only for PostgreSQL `40P01` in the opposed case. All 8,861 deadlock aborts recovered. One sequential SDK order and one raw Npgsql order needed a second retry. The original study and its one-retry evidence remain unchanged.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in multi-before multi-after multi-writes; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
```

To recollect, supply `--sdk /path/to/cohesive --work /new/scratch/directory` with a different scratch path per study and both SDK commits available locally.

## Two-item orders and lock ordering

**Taking both inventory locks in the same order avoided every observed deadlock.** On the [merged SDK](https://github.com/cohesivesystems/cohesive/commit/872fb7c19017e96eee6dd0b4f10dcf7722f6052c), this gave 5.21× the throughput of opposing lock orders (35/36 paired rounds) and reduced p99 by 77.5% (34/36). This measures a deliberately adversarial workload with a 10 ms PostgreSQL `deadlock_timeout`. The timeout and synchronized arrivals strongly affect the cost of a deadlock.

Each [order](multi/TwoLines.cs) reserves one unit each of two distinct SKUs. The six transitions debit two stock rows, submit the order, create two reservations and enqueue one outbox event in a single read-committed transaction. Each order ID is unique. Only lock order changes between the shared-pair cases. The driver keeps line identities and the event payload fixed.

| Eight-client workload | Deadlocks, SDK / EF / Npgsql | SDK orders/s | SDK p50 | SDK p99 | SDK bytes/order |
|---|---:|---:|---:|---:|---:|
| Eight disjoint pairs | 0 / 0 / 0 | 5,015 | 1.37 ms | 2.31 ms | 33,432 |
| Four shared pairs, same order | 0 / 0 / 0 | 3,107 | 2.04 ms | 3.43 ms | 33,313 |
| Four shared pairs, opposing orders | 2,297 / 2,133 / 2,095 | 603 | 12.54 ms | 14.47 ms | 51,577 |

The [driver](multi/RunPairs.cs) launched waves of eight asynchronous requests. Each shared pair has two contenders. In the opposed case one takes A then B and the other B then A. They swap directions between rounds. The application retries the entire order in a fresh transaction once, in canonical order, only after PostgreSQL identifies a deadlock victim (`40P01`). The clock includes that retry. No barrier runs inside timed transactions. Ordering and retry are caller policies in this benchmark. The SDK remains unchanged.

The [three trials](multi/validated/summary.json) covered **41,472 completed orders in 47,997 attempts**. All 6,525 victims recovered. Every batch checked the exact rows and versions of both inventory items, orders, reservations and outbox, including an untouched tenant. Before timing, each implementation also had to pass three checks in each fresh database.

1. Submit the reversed pair in canonical order and observe the two locks. Check the SDK's six successful transition results in order and the terminal trace.
2. Exhaust the second SKU. Reject the order and verify the first debit rolled back.
3. Pause each transaction after its first lock to force a cycle. Require exactly one victim and verify only the winner's effects **before** retry. Check the SDK's interrupted second operation, observe canonical reacquisition and verify both orders exactly once.

With ordered shared pairs, Cohesive delivered **31.3% less throughput than EF Core**, with 35.4% higher p99 and 59.7% fewer allocated bytes per order. Raw Npgsql reached 6,337 orders/s and EF Core reached 4,430. These controls match durable effects. EF uses tracked entities and locking reads. Npgsql uses conditional updates and one creation statement. Neither control builds the SDK's execution history, so these comparisons have a different scope from the journaled single-item study below.

### Replay the two-item study

The [checker](../../../../cohesive_evals/order_multi.py) verifies the schedule, both requested keys, victim states and retry counts. The shared collector verifies source and trial hashes. Table values are medians across 36 measured batches per case and implementation. Percentage changes use the median of within-round ratios. Each of three fresh Linux processes and PostgreSQL 17.10 databases ran two warmup rounds and 12 measured rounds of 128 orders per batch with rotating case and implementation order.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study multi
```

To recollect, append `--sdk /path/to/cohesive --work /new/scratch/directory` with the pinned revision available locally.

## Racing for limited inventory

On the [merged SDK](https://github.com/cohesivesystems/cohesive/commit/872fb7c19017e96eee6dd0b4f10dcf7722f6052c), eight clients compete for the same inventory. **With four units for eight buyers, rollback of unwritten decisions increased throughput by 68–73% against SDK commit and 15% against EF Core with equivalent evidence.** These short synchronized bursts exercise saturation of one locked SKU. They do not predict service capacity at a general traffic mix.

### What ran

The [native driver](races/StockRace.cs) measured 147,456 logical requests across 241,019 attempts. Each request reads stock, submits that revision to the atomic process and refreshes only on a stale result. One clock covers the original read, all attempts, evidence reads where supplied and any retries. There is no application gate or shared revision hint. Each wave launches eight asynchronous requests against one SKU and waits for all eight before moving to a fresh SKU. All eight requests were in flight together in 18,429 of 18,432 measured waves, including both launch schedules and all four implementations. This measures overlapping requests, not simultaneous database execution.

| Eight requests per wave | Initial units | Expected final outcomes |
|---|---:|---|
| Last unit, distinct order IDs | 1 | 1 placed, 7 rejected |
| Four units, distinct order IDs | 4 | 4 placed, 4 rejected |
| Four order IDs submitted twice | 2 | 2 placed, 2 replays, 4 rejected |
| Same ID, four requests each for quantity 1 and 2 | 2 | 1 placed, 3 replays, 4 conflicts |

Each workload had 576 waves per arm per schedule. No winner was prescribed. The driver checked all 36,864 committed orders against both their reservation and outbox rows, inventory balances, revision and observation versions and an untouched second tenant. The [replay checker](../../../../cohesive_evals/order_races.py) reconstructs each SKU's winning revision sequence and rejects duplicate debits, overselling, impossible refreshes and incorrect results. It checks the complete normalized evidence for every SDK and journaled EF attempt against feasible locked states between the read and the next refresh. Raw Npgsql exposes no journal, so its check only requires a feasible outcome and matching durable effects. All checks passed.

### Fixed and rotated launch order

The [fixed run](races/validated/summary.json) always launched a quantity-one request first in the conflict workload. It won 357/576 races for the opted-in SDK. The [rotated run](races-rotated/validated/summary.json) moved each [starting position](races/launch.patch) through all eight lanes twice per batch. Quantity one then won 275/576 times. This is why both schedules are reported.

The candidate explicitly opts into `RollbackIfUnwritten`. Both SDK policies share a binary. EF Core enforces the same domain rules and journals the equivalent history. Its business conflicts and stale outcomes roll back while replays and insufficient stock commit. Raw Npgsql omits the journal. Each schedule used PostgreSQL 17.10 on native Linux with three fresh processes and databases, two warmups, 12 rounds per trial and balanced arm order. Each table entry is the median of 36 within-round ratios over 128-request batches. Throughput counts logical requests including refusals. Costs include retry work. Lower latency and allocations and higher throughput favor the candidate.

| Race | Requests/s vs SDK commit | p99 vs SDK commit | Requests/s vs EF | p99 vs EF | Bytes/request vs EF |
|---|---:|---:|---:|---:|---:|
| Last unit, fixed | +24.98% | −20.38% | +26.06% | −22.02% | −54.77% |
| Last unit, rotated | +47.25% | −32.77% | +46.37% | −28.78% | −54.86% |
| Four units, fixed | +72.74% | −32.28% | +15.33% | −11.34% | −58.35% |
| Four units, rotated | +68.37% | −36.80% | +15.04% | −8.53% | −56.94% |
| Duplicates, fixed | +45.23% | −18.23% | +26.55% | −26.54% | −58.60% |
| Duplicates, rotated | +60.82% | −35.53% | +30.94% | −28.95% | −57.08% |
| Conflicts, fixed | +26.60% | −17.08% | +14.12% | −12.89% | −57.87% |
| Conflicts, rotated | +40.57% | −21.72% | +28.11% | −18.26% | −57.97% |

All three trial medians favored the opt-in for throughput against SDK commit and EF in each case. Four-unit retries fell from 10,280 to 6,266 fixed and 10,214 to 7,918 rotated against SDK commit. Each count covers 4,608 requests. The number of attempts changes with scheduling, so this comparison includes the effect on retries. It does not isolate the cost of one rollback. The last-unit and conflicting-ID workloads required zero retries. Against raw Npgsql, throughput ranged from +1.29% to +58.18%, with 1.85–2.44× the allocation per request. The conflicting-ID p99 against raw Npgsql was close to even (+0.16% fixed and −0.44% rotated).

### Reproduction

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in races races-rotated; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
```

For native collection add `--sdk /path/to/cohesive --work /new/path` with a new directory per study. Replay verifies the published revision, source overlays, binaries and compressed trial hashes. The [success-only budgets](#performance-budgets) remain specific to their original workload.

## Rollback of unwritten completions

[SDK #1090](https://github.com/cohesivesystems/cohesive/pull/1090) adds an explicit [PostgreSQL completion policy](https://github.com/cohesivesystems/cohesive/blob/48c5a144bb6355756f8072551ca2596408590a13/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs). The default remains commit. The [opted-in fixture](unwritten/rollback.patch) uses Read Committed with side-effect-free locked reads on plain tables. Any creation, general relation query or write obligation, including a staged update, requires commit on success. A handled refusal after a debit still commits that debit. The physical transaction ending does not change the business outcome, operation history or terminal value.

We pinned [48c5a144](https://github.com/cohesivesystems/cohesive/commit/48c5a144bb6355756f8072551ca2596408590a13) for four native Linux studies on PostgreSQL 17.10. Three mixed studies each measured 36,864 logical requests with 4,608 additional retry attempts, with 41,472 total attempts per study. A separate success-only study measured 110,592 placements. That gives **221,184 measured logical requests**. All schedules used three fresh processes and databases, two warmups and 12 measured rounds per trial. Percentages are medians of 36 within-round ratios. Negative latency and cost changes favor the candidate. Higher throughput is better.

### Same SDK, different completion policy

The [paired driver](unwritten/pair-sdk.patch) replaces the unjournaled EF arm with the same SDK using explicit commit. Both SDK arms share a binary, database fixture and process definition. The other two arms remain EF Core with equivalent rules and evidence, and raw Npgsql without that evidence. Replay checks the same placement SQL, independently constructed histories and all attempts under both policies. Each stale request includes the refused attempt, refresh and successful retry. The [mixed schedule](#mixed-order-outcomes) has 16 independent SKUs. It forces one retry per SKU and measures no contention between clients on the same SKU.

| Rollback vs SDK commit | CPU/request | Bytes/request | Overall p50 | Overall p99 | Requests/s |
|---|---:|---:|---:|---:|---:|
| [Fixed](unwritten/fixed/validated/summary.json), one client | −10.05% | +0.21% | −14.93% | −1.71% | +11.64% |
| Fixed, eight clients | −15.77% | +0.05% | −28.63% | −19.48% | +32.17% |
| [Rotated](unwritten/rotated/validated/summary.json), one client | +0.46% | +0.22% | +5.21% | −9.31% | +3.57% |
| Rotated, eight clients | −5.15% | +0.21% | −19.59% | −14.09% | +19.67% |

At eight clients throughput improved in all six trials and 63/72 rounds. The SDK won 55/72 p99 comparisons. The single-client median varied with the schedule. In the rotated run its trial changes were +13.88%, +5.21% and −20.58%. There is no consistent single-client p50 improvement.

| Path p50 vs SDK commit | Fixed, one client | Fixed, eight clients | Rotated, one client | Rotated, eight clients |
|---|---:|---:|---:|---:|
| First-attempt placement | +0.37% | −7.14% | +9.04% | +2.85% |
| Exact replay | −29.28% | −52.00% | −25.05% | −40.52% |
| Conflicting duplicate | −30.10% | −50.78% | −25.02% | −42.94% |
| Insufficient stock | −31.75% | −50.11% | −25.31% | −39.46% |
| Missing stock | −11.23% | −11.43% | +6.45% | +5.54% |
| Stale + retry | −12.48% | −23.93% | −1.96% | −12.48% |

Conflicts, replays and insufficient stock each improved in 71/72 eight-client rounds. The missing-stock request finds no row to lock. A successful first attempt still writes. The measurements isolate the transaction policy but cannot apportion its cost between PostgreSQL, storage and client scheduling.

At eight clients, rollback reduced conflict p50 relative to EF with evidence by 14.39% fixed and 0.99% rotated. Throughput was 18.70% and 16.90% higher respectively. Bytes per request were about 62% lower than EF and 2.39× those of raw Npgsql. The request mix is synthetic, so the gains depend on how frequently applications lock rows without writing.

### Comparing both EF policies

The [third mixed run](unwritten/ends/validated/summary.json) retains the rotated workload and replaces the default SDK arm with EF committing pre-save conflict and stale decisions. Both EF variants still commit exact replays, insufficient stock and missing stock. Both roll back failed writes. This distinguishes the SDK optimization from a change to the comparison point.

| Opted-in SDK vs EF | Conflict p50 | Stale + retry p50 | Overall p99 | Requests/s |
|---|---:|---:|---:|---:|
| One client, EF rollback | −11.57% | −7.57% | −12.30% | +14.89% |
| One client, EF commit | −32.27% | −17.17% | −12.07% | +12.52% |
| Eight clients, EF rollback | −7.48% | +0.59% | −4.10% | +14.05% |
| Eight clients, EF commit | −49.38% | −16.25% | −8.88% | +17.33% |

### Successful placements and budgets

Both full schedules passed the existing [placement budgets](#performance-budgets). The denominator is now a successful order with stock acquisition and order readback. Relative changes compare the opted-in SDK with EF with evidence, so they cannot isolate a policy effect on a write. The regular write path still commits.

| Success-only vs EF | SDK bytes/order | CPU/order | p50 | p99 | Orders/s |
|---|---:|---:|---:|---:|---:|
| [Retain](unwritten/success/ordinary/summary.json), one client | 25,858 | −4.80% | +1.03% | −12.54% | +2.35% |
| Retain, eight independent SKUs | 26,587 | −10.53% | −1.29% | −11.22% | +4.38% |
| Retain, eight sharing one SKU | 24,670 | −7.52% | −6.57% | −15.08% | +9.02% |
| [Validate](unwritten/success/expanded/summary.json), one client | 26,807 | −2.85% | −0.64% | +1.21% | +0.47% |
| Validate, eight independent SKUs | 27,522 | −10.59% | −4.82% | −5.54% | +6.52% |
| Validate, eight sharing one SKU | 25,622 | −11.03% | −8.57% | −10.84% | +9.62% |

### Replaying the rollback studies

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in rollback-fixed rollback-rotated rollback-ends; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
python3 -m cohesive_evals.order_batching "$probe" --study rollback-success --check-budgets
```

For native collection add `--sdk /path/to/cohesive --work /new/path`, choosing a new output directory for each run. The SDK export comes from the published pin. No SDK patches are applied. CI replays the archived comparisons and applies the existing budgets only to the full success matrix.

## Mixed order outcomes

**Ending the transaction accounts for most of the conflict latency gap.** In eight-client runs a duplicate ID with a changed quantity took Cohesive 78.03% longer at p50 than EF with evidence rolling back the decision. With both committing the decision, Cohesive took 5.44% less time. We kept both comparisons and left [the SDK](https://github.com/cohesivesystems/cohesive/commit/06c362d403972716a1c4820945770b8c01b76422) unchanged.

### What the benchmark measures

Across three studies on native Linux with PostgreSQL 17.10 we measured **110,592 logical requests, 124,416 attempts and 55,296 committed orders**. Each study starts three fresh processes and databases. Each process runs two warmups and 12 measured rounds. A balanced Latin square rotates four implementations. Each round includes one client and eight clients, each handling independent SKUs. This is a deterministic stress mix for branch coverage. The proportions do not estimate production frequencies.

Each [128-request batch](mixed/Mixed.cs) follows 16 independent SKU histories. Each SKU receives one placement, an identical replay, a changed-quantity conflict for the same ID, an insufficient-stock rejection, a missing SKU using the existing order ID, a stale revision followed by a refresh and successful retry, and two more placements. The missing SKU tests precedence over replay. The stale path includes both attempts and the fresh stock read in one latency. No other request receives an extra read outside the transaction. The archive stores the retry attempts after the 128 initial attempts in SKU order.

Timing covers each atomic command and reading its evidence where provided. Both evidence implementations retain the normalized result of **every** attempt. The [independent checker](../../../../cohesive_evals/order_mixed.py) verifies requests, results, stock before-images, prior orders, operations, decisions and terminal events after timing. A separate SQL check validates inventory and versions, all three created rows per order and the untouched tenant after each batch. The preflight command counts describe a successful placement only. Throughput (the existing `ordersPerSecond` field), CPU and bytes use logical requests as the denominator. The `Stale` row includes the retry. `Placed` covers first-attempt successes.

### Rotating the four decisions without writes

Each comparison is the median of 36 within-round ratios against the EF Core domain model with evidence. Each path uses its own batch median. The original EF arm rolls back conflicts and stale decisions. The other arms are the same domain model without a journal and raw Npgsql without equivalent evidence. The [second schedule](mixed/rotate.patch) moves each non-writing decision through all four positions equally within every batch while preserving the same stock history.

| Schedule | CPU | Bytes | Overall p50 | Overall p99 | Requests/s | Conflict p50 | Stale + retry p50 |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Fixed](mixed/validated/summary.json), one client | −8.01% | −62.89% | −3.84% | +7.05% | +2.62% | +27.01% | +0.00% |
| Fixed, eight clients | −2.80% | −61.85% | −0.86% | −9.48% | +1.39% | +56.19% | +17.94% |
| [Rotated](mixed-rotated/validated/summary.json), one client | −4.81% | −62.69% | −6.46% | +4.48% | +2.48% | +29.67% | +2.99% |
| Rotated, eight clients | −0.44% | −61.66% | +1.34% | +14.41% | −7.85% | +83.24% | +24.63% |

At eight clients, conflicts were slower in 35/36 fixed and 36/36 rotated rounds. Identical replays were 4.02% and 6.06% faster by paired p50. Overall throughput and p99 changed direction between runs. Against the lighter Npgsql path, rotated eight-client throughput was 8.74% lower and allocation was 2.39× as high.

### Matched transaction endings

The [SDK commits a completed process](https://github.com/cohesivesystems/cohesive/blob/06c362d403972716a1c4820945770b8c01b76422/src/Cohesive.Processes/Execution/EphemeralProcessExecutor.cs#L169-L173). Both a mismatched duplicate and a stale decision are completed business outcomes here. The [third study](mixed-end/validated/summary.json) retained the rotated input and original EF arm. It replaced the plain EF arm (archive key `domain`) with a [second EF implementation with the same evidence](mixed/end-read.patch) that commits those decisions only when no save was attempted. Failed writes still roll back, including the preflight tests for collisions on later inserts. Both variants use the same locks and domain rules.

| Paired p50 | EF commit vs EF rollback | SDK vs EF rollback | SDK vs EF commit |
|---|---:|---:|---:|
| Conflict, one client | +34.94% | +29.13% | −5.95% |
| Conflict, eight clients | +84.99% | +78.03% | −5.44% |
| Stale + retry, one client | +6.85% | +0.80% | −5.30% |
| Stale + retry, eight clients | +13.32% | +17.51% | +3.29% |

EF commit was slower on conflicts in all 36 eight-client rounds. The eight-client SDK had 4.55% lower throughput than EF rollback and 11.30% higher throughput than EF commit. It allocated about 62% fewer bytes than either. A transaction can hold row locks even on a path without entity changes. This experiment isolates the transaction-ending policy in EF and does not separate server flush cost from client scheduling. Changing how the SDK ends transactions requires a separate correctness review. A completed business refusal can follow earlier writes in other models.

### Reproduction

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in mixed mixed-rotated mixed-end; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study"
done
```

Add `--sdk /path/to/cohesive --work /new/path` for fresh collection in a separate directory per study. Each archive includes the assembly, source and trial hashes. The [success-only budgets](#performance-budgets) remain scoped to their original workload because the request mix, readback and retry costs differ.

## Single-client variability and performance budgets

**No reproducible trace-view regression.** The higher single-client p99 against EF remains a risk in short batches. We kept [SDK #1074](https://github.com/cohesivesystems/cohesive/pull/1074) at [0d1891bf](https://github.com/cohesivesystems/cohesive/commit/0d1891bf8bf4f22481e00ca91602a0d73944952b) after testing the reader directly and repeating the full uninstrumented benchmark. The two follow-ups measured 258,048 new placements.

### Exact binary repeat

The repeat reused the [original benchmark](#first-access-to-an-execution-trace) assemblies and SQL in fresh processes and databases. It measured 110,592 orders across three trials per schedule. Each of 12 rounds per trial used 128 orders per arm per workload. The [retention](traversal-repeat/ordinary/summary.json) and [validation](traversal-repeat/expanded/summary.json) reports compare Cohesive with the EF Core domain model with evidence. All headline numbers include the first requests after each truncate and reseed.

| Single-client p99 vs EF | Original | Repeat | Combined, 72 pairs | Skip first order | Skip first eight |
|---|---:|---:|---:|---:|---:|
| Retain evidence | −1.63% | +6.93% | +1.27% | −1.99% | −2.11% |
| Read and validate | +12.06% | −1.24% | +9.37% | +5.37% | −2.72% |

Combined results use all 72 within-round ratios. The last two columns are sensitivity checks on the same pairs. In validated runs, the first eight requests made up 6.25% of each batch but supplied the p99 request in 34/72 SDK and 30/72 EF batches. The SDK won 33 of 72 pairs. Repeat trial medians were +17.39%, −14.00% and +14.51%.

**The reset does not explain everything.** Pooling all 1,536 single-client validated orders per arm within each process gave higher SDK p99 in five of six trials, with a median difference of +8.29%. Omitting the first eight per batch still gave +9.57% by that measure. This signal warrants monitoring. The direct comparison below does not implicate the new reader. The data cannot rule out a smaller workload-specific tail cost.

| Fresh run vs EF | SDK bytes/order | Bytes | CPU/order | p50 | p99 | Orders/s |
|---|---:|---:|---:|---:|---:|---:|
| Retain, one client | 25,841 | −65.73% | −3.78% | −3.75% | +6.93% | +2.10% |
| Retain, eight independent SKUs | 26,630 | −64.82% | −8.95% | −3.29% | +8.57% | +1.96% |
| Retain, eight sharing one SKU | 24,683 | −65.64% | −9.98% | −8.18% | −8.16% | +9.14% |
| Validate, one client | 26,795 | −64.43% | −5.20% | −2.72% | −1.24% | −1.60% |
| Validate, eight independent SKUs | 27,578 | −63.46% | −6.38% | −2.29% | −3.08% | +3.63% |
| Validate, eight sharing one SKU | 25,636 | −64.26% | −5.99% | −1.03% | −4.91% | +2.48% |

Both uninstrumented runs pass the budgets below. The repeat’s single-client validation throughput fell 1.60% below EF while every workload used less CPU and allocated at least 63% fewer bytes.

### Paired single-client diagnostic

The [diagnostic](variability/profile/summary.json) ran 147,456 checked placements on native Linux with PostgreSQL 17.10, separate from the headline schedules. Each of six fresh processes and databases ran two warmups and 12 measured rounds. Each round rotated four 512-order batches in a balanced Latin square. Every order included evidence validation, stock read, atomic commit and order readback. The [driver](variability/paired.patch) runs the prior array consumer and the current trace view on the **same SDK**. A second identical view arm measures variation without a code change. The previous consumer isolates the reader choice on the current runtime. It does not replay a historical SDK.

| View compared with | First 128 p99 | Remaining 384 p99 | All 512 p99 | Lower p99 in rounds | Lower trial medians |
|---|---:|---:|---:|---:|---:|
| Prior array consumer | −6.03% | −4.70% | −7.61% | 43/72 | 5/6 |
| Identical view | −4.37% | −2.79% | −2.80% | 39/72 | 5/6 |
| EF with evidence | −11.21% | −15.94% | −19.70% | 49/72 | 5/6 |

The nearest-rank p99 moves from the second-slowest order in 128 to the sixth-slowest in 512. The table gives medians of within-round ratios. The identical readers differed by **26.45%** in the median absolute per-round p99 change, despite a signed median of −2.80%. The former measures individual round variability, not uncertainty in the overall median. Pooling 6,144 orders per arm per process instead gives three wins and three losses against the array reader and against EF. Even identical-reader pooled differences ranged from −21.13% to +40.07%. These measures weight bursts differently. The diagnostic supports no consistent reader penalty and cannot establish an end-to-end speedup.

For each view batch we found the request at the p99 rank. Its median time share in the atomic commit was **74.76%** and in evidence validation **0.57%**. Relative to the typical request in that batch, median excess was 1,147 µs in the commit and 6.2 µs in validation. Stage medians need not sum. Recomputing p99 after subtracting each request’s measured validation time shifted the view vs array difference from −7.61% to −6.19%. This sensitivity check leaves indirect effects such as scheduling in place. Eight of 72 ranked requests were in the first eight orders after reset and four overlapped a generation-zero collection. The clocks locate most delay inside the commit but cannot separate PostgreSQL, network and continuation time there.

### Performance budgets

Use **EF Core with the same domain rules and execution evidence** as the reference. The raw Npgsql implementation does less work. These are engineering limits for this pinned placement fixture. They do not predict production service levels.

| Metric | Limit in every workload | Failure rule |
|---|---:|---|
| SDK bytes/order, retain only | ≤28,000 | Median of 36 batches |
| SDK bytes/order, read and validate | ≤29,000 | Median of 36 batches |
| SDK bytes/order relative to EF | ≤40% | Median of 36 paired ratios |
| CPU/order relative to EF | ≤105% | All three trial medians above limit |
| Orders/s relative to EF | ≥95% | All three trial medians below limit |
| p99 relative to EF | ≤125% | All three trial medians above limit |

The [checks](../../../../cohesive_evals/order_budgets.py) apply separately to single-client, eight-client runs with independent SKUs and eight-client runs sharing one SKU on each schedule. They require complete paired data. Each timing trial is a separate process and database with 12 rounds. A sustained p99 breach should trigger a matched investigation before changing the SDK.

The [original view run](#first-access-to-an-execution-trace) peaked at 26,615 and 27,532 median bytes/order across the two schedules. The caps leave about 5% headroom. Keeping an absolute cap prevents an EF allocation increase from masking an SDK regression. As a negative control, the [array reader](decode/expanded/summary.json) exceeds both allocation limits in all three expanded workloads. Timing limits allow 5% sustained CPU or throughput drift from parity and a wider margin for the volatile p99 statistic. We selected them using the previous evidence, repeat, typed decoder and trace-view runs before collecting the uninstrumented repeat.

### Replay and collection

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study variability
for study in traversal traversal-repeat; do
  python3 -m cohesive_evals.order_batching "$probe" --study "$study" --check-budgets
done
```

[CI](../../../../.github/workflows/order-performance.yml) verifies archived trials and enforces the budgets. Fresh measurements need the native harness. Add `--sdk /path/to/cohesive --work /new/path` to `variability` or `traversal`. For `traversal-repeat`, use `--reuse /original/traversal/work --work /new/repeat/path` with a build matching the archived assembly hashes. The repeat also checks runtime, PostgreSQL image, SQL and distinct trial hashes. Keep `--check-budgets` on full comparisons to evaluate new samples after saving both schedules. Instrumented runs are diagnostic only.

## First access to an execution trace

The [earlier profile](#reading-typed-execution-evidence) repeatedly decoded evidence that had already been expanded. This follow-up measures the first read of each fresh order. A compact decision can store the 32 events of a successful placement as selections from immutable metadata. Asking for the full event array constructs a separate record for every event.

### Where the first read spends time

The [baseline](traversal/base/profile/summary.json) used [035d5d1a](https://github.com/cohesivesystems/cohesive/commit/035d5d1ab696320080452a756e0814ee9cd4632e) with prepared typed results. Three native Linux processes each measured 12 rounds of 128 distinct placements after two warmups. All clocks run synchronously after the database operations. The [probe](traversal/profile.patch) times first expansion, scans the expanded trace, decodes the real result and separately reconstructs a record from the resolved marks. The scan and reconstruction measurements overlap work in the complete decode. Do not add the rows.

| Operation | Median ns/order | Bytes/order |
|---|---:|---:|
| Expand the full event array for the first time | 3,851 | 4,472 |
| Walk 32 events and sum their sequence numbers | 44 | 0 |
| Walk and check sequence, continuation, activation and definition | 121 | 0 |
| Build a new immutable record from resolved marks | 184 | 272 |
| Decode the already expanded trace, including operation lookups and outputs | 5,477 | 906 |
| Check the decoded placement against its request | 240 | 47 |

Expansion was the largest isolated cost of reading the trace. [SDK #1074](https://github.com/cohesivesystems/cohesive/pull/1074) adds an indexed [trace view](https://github.com/cohesivesystems/cohesive/blob/0d1891bf8bf4f22481e00ca91602a0d73944952b/src/Cohesive.Processes/Execution/ProcessTraceView.cs). The [consumer](traversal/view.patch) reads each step directly and still checks all identity fields, branch choices, operation occurrences and results. A caller can obtain a complete event or request the whole trace later. Decisions with a private suffix, including protected receipt data or paths beyond the compact capacity, use full expansion. No saving is assumed for those paths.

### Matched first reads

On [0d1891bf](https://github.com/cohesivesystems/cohesive/commit/0d1891bf8bf4f22481e00ca91602a0d73944952b), the [paired diagnostic](traversal/pair.patch) assigns one placement in each adjacent pair to each arm and alternates the order. Both arms run the same view-based decoder. One forces full expansion inside the timer before checking the placement. Using separate results prevents one arm from warming the other’s trace. After timing, both arms reconstruct and compare every event with the complete array. All **147,456 events** matched across 4,608 placements. SDK tests independently compare the view to eager interpretation.

| First decode and validation | Median µs/order | Bytes/order |
|---|---:|---:|
| Force full expansion, then read | 10.82 | 5,447 |
| Read directly | 7.59 | 975 |

Direct access used **29.8% less time** (35/36 rounds) and **82.1% fewer bytes** (36/36). The three trial time reductions were 30.4%, 30.0% and 29.1%. The [summary](traversal/compare/profile/summary.json) uses medians of within-round ratios. This isolates the cost of requiring the full array on the new SDK. The workload exercises first reads of successful compact traces, excluding SQL and network time.

### Native order placement with the view

The [ordinary](traversal/ordinary/summary.json) and [expanded](traversal/expanded/summary.json) schedules retain their historical names. Ordinary consumes the business outcome and verifies evidence after timing. Expanded includes reading and validating the full placement record through the view inside the timer. The name describes the timed work and no longer implies allocating an array of SDK events.

Six native Linux/PostgreSQL 17.10 trials measured 110,592 orders. All 55,296 retained records passed verification. The 13 deterministic histories and SQL matched the prepared-reader study. Each row shows the median of 36 paired changes for Cohesive relative to EF Core with evidence. Lower costs and higher throughput favor Cohesive.

| Schedule and workload | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Ordinary, one client | −3.80% | −0.50% | −1.63% | −0.09% | −65.62% |
| Ordinary, eight independent SKUs | −7.90% | −3.51% | +5.27% | +2.01% | −64.66% |
| Ordinary, eight sharing one SKU | −12.04% | −13.22% | −6.29% | +13.85% | −65.56% |
| Expanded, one client | −7.42% | −7.72% | +12.06% | +2.97% | −64.42% |
| Expanded, eight independent SKUs | −11.94% | −4.26% | −8.35% | +5.89% | −63.51% |
| Expanded, eight sharing one SKU | −6.01% | −4.44% | +0.63% | +5.39% | −64.29% |

With eight clients sharing a SKU and validation in the timer, median SDK allocation was 25,636 bytes/order. The [prior prepared reader](decode/expanded/summary.json) used 30,096 in a separate run. Here EF with evidence used 71,795 and raw Npgsql used 13,618. The latter omits execution evidence. The SDK won 21/36 throughput pairs and 18/36 p99 pairs against EF with evidence.

Single-client p99 with validation was 12.06% higher than EF with evidence. The trial differences were +19.68%, −8.86% and +10.21%. The SDK won 15 of 36 pairs. The retention-only independent-SKU p99 was 5.27% higher. Absolute rates varied substantially between runs for all arms. These comparisons against EF do not establish an SDK regression or improvement in end-to-end latency from the view itself. Only the first-read diagnostic isolates expansion.

### Reproduction

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study trace-stages
python3 -m cohesive_evals.order_batching "$probe" --study trace-pair
python3 -m cohesive_evals.order_batching "$probe" --study traversal
```

Add `--sdk /path/to/cohesive --work /new/output/directory` for fresh collection. Use a separate directory per study. The earlier studies and their pinned revisions remain available below.

## Reading typed execution evidence

[SDK #1074](https://github.com/cohesivesystems/cohesive/pull/1074) adds `ProcessOperationResult.RequireValue<T>()`. The [placement reader](decode/prepared.patch) now uses it for two point reads and three Boolean transition results. The debit string, terminal policy and ordered checks on all 32 events stay in place. The SDK prepares a projection for the CLR type. Portable values, receipt references and the original trace remain available. No additional result cache is used for mutable projections.

### What costs time

The [initial profile](decode/base/profile/summary.json) at [058fb481](https://github.com/cohesivesystems/cohesive/commit/058fb481fd6a0c51c6faebb02aca09ff2237b648) identified the stock result as the largest individual conversion, at 2.08 µs and 800 bytes. Writing both point-read observations to JSON and reading them back into typed wrappers cost 2.81 µs and 928 bytes in total. The three Boolean results took another 1.08 µs. The profile also measures operation lookup, relation identity and terminal output. Unattributed time includes trace checks, record construction, debit handling and clock overhead.

The [paired experiment](decode/compare/profile/summary.json) compares the previous reader and the prepared reader **within the same process on the same native results** at [035d5d1a](https://github.com/cohesivesystems/cohesive/commit/035d5d1ab696320080452a756e0814ee9cd4632e). Each of three Linux processes retains 128 distinct PostgreSQL placements. After four warmup rounds, each of 12 rounds reads every result 16 times per pass. The driver clears the derived record on each read, projects the original decision and evidence again, and checks the complete placement. Each reader has a whole-pass clock and a separate pass with [stage clocks](decode/stages.patch). The [four passes rotate](decode/compare.patch) to balance order and predecessor.

| Stage per record | Previous ns | Prepared ns | Previous bytes | Prepared bytes |
|---|---:|---:|---:|---:|
| Stock point read | 1,152 | 212 | 800 | 64 |
| Prior order point read | 403 | 114 | 128 | 24 |
| Three Boolean results | 551 | 256 | 0 | 0 |
| Six operation lookups | 527 | 520 | 0 | 0 |
| Relation identity checks | 312 | 317 | 120 | 120 |
| Terminal output | 386 | 395 | 0 | 0 |
| Complete check without stage clocks | 4,859 | 4,063 | 1,804 | 975 |

The complete check took **35.4% less time and 46.3% fewer allocated bytes** by median within-round ratio. It won all 36 pairs on each metric. Per-process time reductions were 37.8%, 32.6% and 34.8%. The table shows separate medians. Dividing them gives a different result because absolute timings varied substantially by process. This is warm repeated consumption, excluding preparation, SQL, network and the cost of producing evidence. The 73,728 reads per reader per pass type reuse 384 distinct orders.

### Native order placement

Six uninstrumented Linux/PostgreSQL 17.10 trials cover 110,592 new placements against both EF Core controls and raw Npgsql. The driver verified 55,296 retained records. All 13 deterministic histories and the command sequences matched the prior four-arm study. The [ordinary](decode/ordinary/summary.json) timer includes creating and retaining evidence. The [expanded](decode/expanded/summary.json) timer also includes reading and checking it. These are separate executions, each using the same four-arm design as the [original comparison](#equivalent-order-placement-evidence).

The table compares Cohesive with **EF Core with evidence**. Each entry is the median of 36 paired changes. Lower costs and higher throughput favor Cohesive.

| Schedule and workload | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Ordinary, one client | −3.48% | −2.62% | −2.66% | +2.74% | −65.72% |
| Ordinary, eight independent SKUs | −4.52% | +2.26% | −1.92% | +2.14% | −64.75% |
| Ordinary, eight sharing one SKU | −6.65% | −4.55% | −1.80% | +4.02% | −65.60% |
| Expanded, one client | −2.85% | −0.62% | −2.32% | +0.31% | −58.50% |
| Expanded, eight independent SKUs | −6.88% | −3.72% | −0.45% | +5.64% | −57.54% |
| Expanded, eight sharing one SKU | −4.87% | −5.31% | −10.77% | +6.63% | −58.02% |

For eight clients sharing one SKU with validation inside the timer, median SDK allocation was 30,096 bytes/order, compared with 71,733 for EF with evidence and 13,613 for raw Npgsql. Npgsql omits process evidence. Throughput and p99 favored the SDK over EF with evidence in 26 of 36 pairs each. With independent SKUs and retention only, p50 favored EF by the paired comparison (+2.26% SDK latency). These full-order comparisons do not isolate the effect of changing readers. Only the paired reader experiment does.

### Reproduction

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study decode-base
python3 -m cohesive_evals.order_batching "$probe" --study decode-compare
python3 -m cohesive_evals.order_batching "$probe" --study decode
```

Add `--sdk /path/to/cohesive --work /new/output/directory` with a distinct directory for each collection. Both pinned SDK commits must be available locally. Replay verifies sources, exported binaries, raw hashes, observed rules, clock counts and all normalized examples.

## Single-client p99 investigation

The [original evidence comparison](#equivalent-order-placement-evidence) showed Cohesive p99 above EF with evidence by 7.56% for retention and 2.49% for reading and validating the record. **The follow-up found no repeatable end-to-end SDK penalty.** The SDK remains [17570d3b](https://github.com/cohesivesystems/cohesive/commit/17570d3beaa1c20117b6823a41ef5060a5d1c532). The two experiments below measured 184,320 additional orders on native Linux and PostgreSQL 17.10.

### Sensitivity to batch order and resets

A batch’s nearest-rank p99 is the second-slowest of 128 placements. Every batch follows a truncate and reseed. In the original ordinary run, excluding just the first placement changed the paired difference from +7.56% to −0.48%. This sensitivity check cannot identify which part of the reset affects latency. All headline measurements include the entire batch.

The [diagnostic](single-tail/clock.patch) ran six fresh processes and databases per schedule with a single client. Each of 12 rounds ran the SDK and EF twice, alternating ABBA and BAAB. Pairing adjacent batches gives 144 comparisons per schedule. Comparing each store’s first appearance against its second gives 72 same-store comparisons. The [retained](single-tail/ordinary/summary.json) and [expanded](single-tail/expanded/summary.json) reports keep trial ratios separately because batches within a process share conditions.

| Median paired p99 change | Retain | Read and validate |
|---|---:|---:|
| SDK vs EF with evidence | −8.23% | −10.37% |
| SDK first vs second | +11.53% | −2.72% |
| EF first vs second | +5.31% | −4.36% |
| SDK vs EF stock read | −8.93% | −10.99% |
| SDK vs EF atomic commit | −14.41% | −17.83% |
| SDK vs EF order readback | −6.78% | −4.42% |

The SDK had lower end-to-end p99 in five of six trials per schedule. Commit was the largest measured phase and favored Cohesive in all twelve trials. Checking the evidence did cost more on the SDK. For each batch’s p99 request, median check time was 18.15 µs for Cohesive and 0.67 µs for EF, which already held typed results. This check only runs inside the expanded timer. Stage percentiles come from separate rankings and cannot be added. These instrumented timings serve as diagnostics only.

### Original benchmark repeated without instrumentation

The six repeat trials used the original assembly hashes, SDK, SQL, runtime and four-arm schedule with fresh processes and databases. Each row compares Cohesive to EF with evidence over 36 within-round ratios. Negative costs and positive throughput favor Cohesive.

| Schedule and workload | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Ordinary, one client | −4.86% | −3.58% | −10.23% | +1.95% | −65.69% |
| Ordinary, eight independent SKUs | −6.10% | −0.96% | −0.44% | +3.95% | −64.76% |
| Ordinary, eight sharing one SKU | −8.22% | −4.72% | −8.02% | +8.25% | −65.60% |
| Expanded, one client | −3.86% | −1.69% | −5.75% | +3.69% | −57.40% |
| Expanded, eight independent SKUs | −4.97% | −2.33% | −0.56% | +3.32% | −56.44% |
| Expanded, eight sharing one SKU | −5.40% | −2.60% | −2.04% | +2.61% | −56.84% |

In the repeat, all three trial medians favored Cohesive on single-client p99 in each schedule. Combining all original and repeat pairs gives −3.17% (39/72 faster) for [retention](ef-repeat/ordinary/summary.json) and +0.08% (36/72 faster) for [validation](ef-repeat/expanded/summary.json). With the same binaries the result changed direction, and the combined win counts were near half. Treat the earlier gap as benchmark variability. The repeat alone is also insufficient to claim a durable p99 advantage. The allocation savings held in all paired batches and throughput was higher in the six repeat summaries.

### Replay both checks

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study single-tail
python3 -m cohesive_evals.order_batching "$probe" --study ef-repeat
```

For fresh diagnostics, add `--sdk /path/to/cohesive --work /new/diagnostic-directory` to the first command. To repeat an existing evidence build, add `--reuse /original/ef-evidence-work --work /new/repeat-directory` to the second. Reuse checks assembly hashes against the archived [original manifest](ef-evidence/ordinary/inputs.json). Replay rejects a changed build, SQL, runtime or recycled trial file.

## Equivalent order placement evidence

This comparison uses [Cohesive 17570d3b](https://github.com/cohesivesystems/cohesive/commit/17570d3beaa1c20117b6823a41ef5060a5d1c532) and the [EF domain model](domain/Placement.cs) below. It measures the cost of recording **what happened to an order**. EF runs with and without a journal in the same executable. Both use the same domain logic, context pooling, locking reads and batched save. The untimed command probe checks identical SQL between the two EF arms. The fourth arm is hand-written Npgsql. The previous plain EF comparison remains archived below.

### What counts as equivalent

The [EF journal and SDK adapter](ef-evidence/Evidence.cs) expose an ordered record of the instance and attempt, stock and prior order observed under lock, decisions, transition results, failure and terminal outcome. A successful placement has 32 events including six operation results. EF takes snapshots as the [store](ef-evidence/receipt.patch) acts. Cohesive supplies its native evidence, which the adapter reads using the compiled plan. Equivalence covers this placement process. EF does not reproduce general SDK capabilities such as plan identities or resumable process state.

For a failed batched save, EF uses PostgreSQL’s reported table to identify the failing logical operation. The journal keeps the staged sequence and exposes the comparable prefix through the failure. A successful step can still roll back. Separate database checks verify the effects, including reservation and outbox collisions. Each trial archives 13 untimed examples per implementation, including replay, stale input, rejection and missing stock. [Replay](../../../../cohesive_evals/order_batching.py) checks both against independently specified histories and post-transaction stock. Malformed keys are checked separately before execution.

### What the timer includes

Both implementations retain their native results through a 128-order batch in preallocated slots. The [ordinary schedule](ef-evidence/ordinary/summary.json) includes creating the evidence and consuming the business outcome. The [expanded schedule](ef-evidence/expanded/summary.json) also reads and checks the common record before releasing the per-SKU gate. This includes projecting and decoding SDK operation results. EF already has typed values. Neither schedule times serialization, durable trace storage, HTTP or broker delivery.

After timing, the driver checks every retained record, reconstructs each SKU’s stock history by revision and verifies the committed rows. Archives contain batch verification counts and deterministic examples. Individual timed traces are discarded after verification. Compare arms within the same schedule because the earlier domain study had a different result lifetime and consumer.

### Paired results

Six native Linux trials on PostgreSQL 17.10 covered 110,592 orders, including 55,296 with checked execution records. Each schedule used three trials of 12 balanced rounds, three workloads, four arms and 128 orders per batch. Each change is the median of 36 within-round ratios. Higher orders/s and lower costs favor the first arm.

| Schedule and workload | Comparison | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Ordinary, one client | SDK vs EF with evidence | −0.84% | +1.59% | +7.56% | −0.30% | −65.68% |
| Ordinary, one client | EF with evidence vs domain EF | −1.62% | −0.67% | −0.67% | +1.16% | +0.74% |
| Ordinary, eight independent SKUs | SDK vs EF with evidence | −7.20% | −2.48% | −1.80% | +5.19% | −64.77% |
| Ordinary, eight independent SKUs | EF with evidence vs domain EF | −0.38% | +0.66% | +1.44% | −0.97% | +0.72% |
| Ordinary, eight sharing one SKU | SDK vs EF with evidence | −8.59% | −11.62% | −9.04% | +7.18% | −65.58% |
| Ordinary, eight sharing one SKU | EF with evidence vs domain EF | +1.66% | +2.23% | −7.00% | −0.85% | +0.78% |
| Ordinary, eight sharing one SKU | SDK vs Npgsql | −15.36% | −21.67% | −14.44% | +25.52% | +81.25% |
| Expanded, one client | SDK vs EF with evidence | −2.09% | −2.12% | +2.49% | +1.00% | −57.46% |
| Expanded, one client | EF with evidence vs domain EF | −0.13% | +0.88% | −1.10% | −1.48% | +0.80% |
| Expanded, eight independent SKUs | SDK vs EF with evidence | −4.70% | −1.80% | −8.29% | +5.19% | −56.49% |
| Expanded, eight independent SKUs | EF with evidence vs domain EF | −0.45% | −1.31% | +3.88% | +0.56% | +0.80% |
| Expanded, eight sharing one SKU | SDK vs EF with evidence | −5.50% | −3.59% | −6.80% | +4.69% | −56.91% |
| Expanded, eight sharing one SKU | EF with evidence vs domain EF | −1.76% | −3.39% | −5.44% | +1.61% | +0.84% |
| Expanded, eight sharing one SKU | SDK vs Npgsql | −18.58% | −17.49% | −8.32% | +17.09% | +127.35% |

On the shared SKU, ordinary median allocations were 24,684 bytes/order for Cohesive, 71,660 for EF with evidence and 71,115 for domain EF alone. Adding evidence to EF cost 0.72–0.84% in paired allocations across the six cells. That small increment leaves most of the allocation difference in the underlying implementations. Raw Npgsql used 13,617 bytes per shared-SKU order in the ordinary schedule and omits execution evidence.

The SDK allocated less than EF with evidence in every pair. Throughput and tail latency varied. On the shared SKU the SDK won 22 of 36 throughput pairs in each schedule. The three ordinary trial medians were +16.2%, −0.1% and +1.7% for orders/s and −14.6%, −21.2% and +7.1% for p99. Expanded throughput moved +15.0%, +3.4% and +2.1%, with p99 moving −9.7%, −6.8% and +1.0%. Single-client p99 favored EF in both pooled summaries. No timed order needed a retry, so these results do not measure retry-heavy workloads.

### Replay the evidence comparison

```sh
python3 -m cohesive_evals.order_batching benchmarks/order-fulfillment/probes/order-placement --study ef-evidence
```

Add `--sdk /path/to/cohesive --work /new/output/directory` for fresh collection. The [ordinary](ef-evidence/ordinary/inputs.json) and [expanded](ef-evidence/expanded/inputs.json) manifests pin the inputs and raw trial hashes. All earlier schedules remain unchanged.

## EF Core domain model for order placement

This comparison keeps [Cohesive 17570d3b](https://github.com/cohesivesystems/cohesive/commit/17570d3beaa1c20117b6823a41ef5060a5d1c532) fixed. The new [EF Core domain model](domain/Placement.cs) occupies the previous guarded SQL control slot. The other three arms are the production SDK, plain EF Core and hand-written Npgsql. Historical schedules and pins remain available below.

### What the implementations do

Both EF implementations use [the same store](domain/domain.patch) with pooled contexts, compiled read-only queries, two locking reads, a tracked revision fence and one batched `SaveChangesAsync` in a read-committed transaction. The domain path validates request keys, authorizes tenant and entity identity, checks required order fields and delegates the debit to the tracked inventory entity. It computes both new versions before mutating stock. A successful submission produces a submitted order, a reservation and a durable outbox row. The C# types and constructors enforce the fixed field shapes. Plain EF keeps its inline business rules.

The [Cohesive definition](matrix/SdkStore.cs) applies the same placement rules through two point reads and four transitions. This comparison covers the entity and transition behavior of that definition. EF does not implement the general portable value validator, process interpreter or ordered execution evidence. In both schedules Cohesive retains the evidence. Only the [expanded schedule](domain/expanded/summary.json) traverses the SDK process trace and checks all six results inside the timer. The [ordinary schedule](domain/ordinary/summary.json) consumes the business outcome. Neither schedule measures HTTP or broker delivery.

### Checks before timing

In addition to the [nine original checks](matrix/Fixture.cs), the [rule fixture](domain/RuleChecks.cs) records twelve cases for every arm. These cover missing stock, rejected quantities before stale revisions, an exact-stock order, replay and conflict before a debit, a different SKU and rollback on a reservation collision. It verifies effects directly in PostgreSQL, including the other tenant. The SDK and domain EF both reject blank IDs and SKUs. Three direct EF domain tests also reject a foreign tenant, a mismatched identity and a missing status. Those three tests exercise invalid in-memory rows separately from database behavior.

Replay checks the outcomes against independent expectations and requires the two EF command sequences to match exactly. The regression tests compare the three returning arms’ commands with the previous study. All six trials used the same executable and captured identical EF SQL in the untimed command probe.

### Results

Each schedule measured 55,296 orders, three native Linux/PostgreSQL 17.10 trials with 12 rounds, three workloads, four arms and 128 orders per cell. The order rotates to balance position and predecessor. Each percentage is the median of 36 within-round ratios for the named comparison. Ratios of separate arm medians can differ. Positive orders/s and negative values elsewhere favor the first implementation.

| Access and workload | Comparison | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Ordinary, one client | SDK vs domain EF | −3.9% | +0.8% | +0.5% | −0.1% | −65.4% |
| Ordinary, eight independent SKUs | SDK vs domain EF | −8.0% | −4.0% | −4.4% | +6.0% | −64.4% |
| Ordinary, eight sharing one SKU | SDK vs domain EF | −6.5% | −3.4% | −5.7% | +4.8% | −65.3% |
| Ordinary, eight sharing one SKU | SDK vs plain EF | −6.0% | −2.7% | −0.6% | +3.8% | −65.3% |
| Ordinary, eight sharing one SKU | SDK vs Npgsql | −17.4% | −18.3% | −6.6% | +17.7% | +81.5% |
| Ordinary, eight sharing one SKU | Domain EF vs plain EF | +1.1% | +1.1% | +0.8% | −3.3% | +0.01% |
| Expanded, one client | SDK vs domain EF | −10.9% | −12.1% | −12.4% | +14.2% | −59.4% |
| Expanded, eight independent SKUs | SDK vs domain EF | −8.1% | −4.0% | −4.3% | +4.6% | −58.4% |
| Expanded, eight sharing one SKU | SDK vs domain EF | −9.3% | −6.3% | −3.6% | +8.5% | −59.0% |
| Expanded, eight sharing one SKU | SDK vs plain EF | −6.3% | −5.1% | +2.7% | +2.8% | −59.0% |
| Expanded, eight sharing one SKU | SDK vs Npgsql | −15.5% | −20.6% | −9.0% | +23.1% | +114.0% |

With eight clients sharing a SKU, ordinary median bytes/order were 24,665 for Cohesive, 71,037 for domain EF, 71,017 for plain EF and 13,591 for Npgsql. Domain EF and plain EF allocated nearly identical amounts. The domain model delivered 3.3% fewer orders/s than plain EF on that workload, with trial medians of −2.9%, −5.1% and +0.1%. This run gives little evidence for a large validation cost.

Cohesive beat domain EF on ordinary shared-SKU throughput in 25 of 36 rounds and on p99 in 24. With one client, ordinary throughput and p99 were within 0.5%. In the expanded shared-SKU comparison, p99 changed by −11.8%, −1.5% and +4.1% across trials. Absolute speeds varied across schedules, so differences between their ratios do not isolate the cost of evidence traversal. The SDK allocated 29,147 B/order with traversal.

### Replay the EF domain comparison

```sh
python3 -m cohesive_evals.order_batching benchmarks/order-fulfillment/probes/order-placement --study domain
```

Add `--sdk /path/to/cohesive --work /new/output/directory` to collect six fresh trials. The [ordinary](domain/ordinary/inputs.json) and [expanded](domain/expanded/inputs.json) manifests pin the SDK, added C# files, driver patches, images, binaries and raw trial digests. This study changes the evaluation only.

## Sharing process trace metadata

[SDK 17570d3b](https://github.com/cohesivesystems/cohesive/commit/17570d3beaa1c20117b6823a41ef5060a5d1c532) keeps all 32 ordered process events and six operation results while sharing immutable metadata for the beginning of a trace. For the same warmed placement, appending those events fell from **960 to 0 bytes**. The whole synchronous order saved **936 bytes** after accounting for the larger decision-local bookkeeping.

### Finding the cost and reproducing the early exit

In the [previous shared-SKU profile](transition-trace/after/summary.json), process frames accounted for the largest positive allocation difference from Npgsql, about 8.2 KB/order. The [fresh baseline](process-prefix-first/before/summary.json) attributed about 7.9 KB to process frames. Grouping by both object type and nearest process frame put trace blocks first. Allocation ticks attributed 826 bytes/order to blocks at `Engine.AddTrace` and another 85 at `EphemeralProcessTrace.Append`. Type-only totals such as `PortableValue` combine many unrelated callers. Frame and type views overlap.

The [first implementation](https://github.com/cohesivesystems/cohesive/commit/7a507b6c68bd88d976d912d29086b18cef1e9035) allowed one entry per position. It removed the blocks on a successful path in isolation, but the [native profile](process-prefix-first/after/summary.json) still sampled about 911 bytes/order in blocks. Native behavior checks start with a missing SKU. We reproduced the discrepancy by adding a single missing-stock request before the same 2,048 successful warmups. All other measured requests were successful.

| SDK | First path | Append bytes/order | Entire synchronous order |
|---|---|---:|---:|
| [ecc5c3e3](process-prefix-first/before-meter/summary.json) | Successful | 960 | 14,448 |
| [7a507b6c](process-prefix-first/after-meter/summary.json) | Successful | 0 | 13,504 |
| [ecc5c3e3](process-prefix/before-meter/summary.json) | Missing SKU | 960 | 14,448 |
| [7a507b6c](process-prefix/first-meter/summary.json) | Missing SKU | 960 | 14,464 |
| [17570d3b](process-prefix/after-meter/summary.json) | Missing SKU | 0 | 13,512 |

These are medians of 16 synchronous calls per row on macOS arm64, .NET 10.0.13. The [meter](process-prefix/prefix-sdk.patch) measures every append on the calling thread. The [successful](process-prefix/prefix-driver.patch) and [missing-first](process-prefix/missing-driver.patch) fixtures run the compiled process and four transitions with fixed read results. Outside the counter they check the published event count, terminal event and six completed operations. All 80 SHA-256 digests of ordered process evidence and operation results sorted by node ID matched. Every sample is retained. A duplicate baseline run was identified by its source pin and replaced with the actual prototype control.

Each compiled plan can now share up to four metadata variants at each of the first 32 positions. A decision keeps its token, matched length and two bits per selection. A token change, protected receipt, interaction, unsupported event, fifth variant or longer trace sends the remaining events to private blocks. Expansion uses the actual selections in order. This trades one bounded table and immutable entries per live plan for less per-order storage. Cold or highly varied paths may benefit less. The optimization changes neither host invocation nor transaction behavior.

The [prototype runs](process-prefix-first/combined.json) are development evidence. They showed only a 0.2% median allocation decrease in matched workers. Some overlapped with local SDK builds and tests, so we exclude their timings from the final comparison.

### Final allocation profiles

With eight clients sharing one SKU, the [baseline](process-prefix/before/summary.json) and [final](process-prefix/after/summary.json) Linux profiles each measured 16,384 orders per arm, one initial inventory read and 16,383 handoffs. The process allocation counter fell from **25,830 to 24,852 B/order** for Cohesive. Npgsql measured 13,812 and 13,772 B/order respectively. Trace blocks at the two process sites accounted for an estimated 1,093 B/order before the change. No such blocks were sampled afterwards. Total EventPipe weights were within 0.9% of independent allocation counters. Individual site weights are estimates.

### Native results

The [ordinary](process-prefix/ordinary/summary.json) and [expanded](process-prefix/expanded/summary.json) schedules each cover 55,296 orders on Linux and PostgreSQL 17.10, including a guarded SQL control. Each comparison is the median of 36 within-round ratios over three trials. Higher orders/s is better. Both SDK schedules retain full evidence. Expanded access also traverses the process trace and checks all operation results inside the timer. The conventional implementations fulfill the business contract without building process traces.

| Workload | Control | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Ordinary, single | Npgsql | −10.8% | −10.7% | −9.2% | +12.3% | +70.4% |
| Ordinary, eight independent SKUs | Npgsql | −4.6% | −14.8% | −2.0% | +14.8% | +73.7% |
| Ordinary, eight sharing one SKU | Npgsql | −18.1% | −22.2% | −14.4% | +24.0% | +81.2% |
| Ordinary, single | EF Core | −11.0% | −4.5% | −12.7% | +7.2% | −65.4% |
| Ordinary, eight independent SKUs | EF Core | −10.0% | −3.3% | −8.0% | +6.7% | −64.5% |
| Ordinary, eight sharing one SKU | EF Core | −11.5% | −9.7% | −19.0% | +14.2% | −65.3% |
| Expanded, eight sharing one SKU | Npgsql | −22.5% | −14.0% | −16.2% | +18.2% | +114.2% |
| Expanded, eight sharing one SKU | EF Core | −1.7% | −0.9% | −14.2% | +3.5% | −59.1% |

For the shared SKU, ordinary median allocations were 24,662 B/order for Cohesive, 13,610 for raw Npgsql and 71,206 for EF Core. The Cohesive median with traversal was 29,139 B/order. Across sessions the ordinary allocation ratio to Npgsql moved from 1.88× to **1.81×** and the expanded ratio from 2.21× to **2.14×**. Absolute speeds varied considerably across sessions and schedules. Use the within-round comparisons above for the controls and the matched runs below for the SDK change.

All six trials retained the previous SQL commands and checked missing inventory, invalid quantities, insufficient stock, stale revisions, replay, conflicts, rollback on a last-insert collision, last-unit races and duplicate placement. No changes to atomic writes, authorization, transition ordering or transaction boundaries were needed.

### Matched process libraries

The [first pass](process-prefix/paired/summary.json) and [repeat](process-prefix/repeat/summary.json) compare ecc5c3e3 and 17570d3b on the same worker and dependencies, exchanging only `Cohesive.Processes.dll`. Each launch rotates all six permutations of three workers. Reversing which revision runs twice gives a matched pair. After seeing higher pooled p99 in the first pass, we added a [third](process-prefix/third/summary.json) and [fourth](process-prefix/fourth/summary.json) pass with the same binaries. We include every launch. Results use the median of all 24 geometric pair ratios across 110,592 orders. Pooled p99 uses all 768 requests per worker per launch.

| Candidate vs ecc5c3e3 | First pass | Repeat | Third | Fourth | [Combined](process-prefix/combined.json) | Favorable pairs |
|---|---:|---:|---:|---:|---:|---:|
| Bytes/order | −3.8% | −3.8% | −3.9% | −3.6% | **−3.7%** | 24/24 |
| Orders/s | +4.0% | −0.2% | +4.1% | +5.9% | +3.0% | 15/24 |
| Pooled p99 | +18.4% | +3.9% | −2.6% | −3.6% | +1.7% | 10/24 |
| Batch p50 | −0.5% | +1.1% | −1.5% | −1.8% | −0.6% | 12/24 |
| Batch p99 | −0.6% | −4.2% | +0.9% | −1.0% | −1.5% | 13/24 |

Every pair saved 2.8–4.8% in allocations. All matched orders finished without retries. The first two passes together showed a 12.4% increase in pooled p99. Both follow-up passes favored the new build on that metric. Median spread between identical workers ranged from 16.0–25.1% for pooled p99 and 11.9–14.3% for throughput across passes. The comparisons with EF Core and Npgsql retained their speed advantage. The change in tail latency relative to the previous SDK remains uncertain, including the possibility of a small regression.

### Reproduce the process trace comparison

```sh
python3 -m cohesive_evals.order_allocations benchmarks/order-fulfillment/probes/order-placement --study process-prefix
```

Use `--study process-prefix-first` for the original single-path experiment. Add `--sdk /path/to/cohesive --work /new/output/directory` to collect a fresh run with the pinned commits available. The final study replays 221,184 timed placements, 65,536 profiled orders and the missing-SKU control. The prototype study separately replays 165,888 timed placements and 65,536 profiled orders.

## Reducing transition trace allocations

[SDK ecc5c3e3](https://github.com/cohesivesystems/cohesive/commit/ecc5c3e307f7c5456e0ef4883af79ee078a5d89c) reuses immutable transition metadata across decisions on the same compiled plan. The largest avoidable cost was creating event objects. Six read events alone cost 432 bytes per order. Reusing those plus four outcomes and two admission events saved **864 bytes** on the warmed fixture. All 17 events still appear in order, including repeated observations.

### Where the savings come from

The [fixture](transition-trace/trace-driver.patch) executes two fixed reads and four real transitions synchronously. We metered [13ff2f50](transition-trace/before-sdk.patch) and [ecc5c3e3](transition-trace/after-sdk.patch) after 2,048 warmups each on macOS arm64, .NET 10.0.13. All 32 SHA-256 digests of the four transition evidence records, ordered process evidence and six operation results sorted by node ID matched. Serialization and verification ran outside the allocation counters.

| Median bytes/order across 16 calls per build | [Previous](transition-trace/before-meter/summary.json) | [Current](transition-trace/after-meter/summary.json) |
|---|---:|---:|
| Event construction | 1,320 | 456 |
| Trace buffer creation and growth | 592 | 544 |
| Evidence publication including final trace | 584 | 464 |
| **Measured trace stages** | **2,496** | **1,464** |
| **Whole synchronous placement** | **15,448** | **14,448** |

Trace stages fell 41.3%. Four additional references to the per-plan metadata arrays cost 32 bytes, leaving a net saving of 1,000 bytes per placement. The [raw calls](transition-trace/after-meter/counters.json) include one at 17,096 bytes. The fixed path excludes cold setup. A live plan can retain one metadata event at each of its first 16 positions. Reads, predicates and outcomes must match the position, kind, node, access and detail exactly. Different paths can see fewer hits. Initializations, writes, payloads and each decision’s builder stay local. A full builder transfers its array to the immutable trace.

In separate Linux profiles with eight clients sharing one SKU, weighted EventPipe samples for event objects and their arrays fell from about [1,971](transition-trace/before/summary.json) to [1,152](transition-trace/after/summary.json) bytes/order. Independent process counters fell from 26,458 to 25,677 for Cohesive, with raw Npgsql at 13,673 and 13,693 respectively. Each marked batch had 16,384 orders, one inventory read and 16,383 handoffs. Sampling weights were within 0.9% of total allocation counters in all four batches. The synchronous and database fixtures measure different paths.

### Native placement and readback

The [ordinary run](transition-trace/ordinary/summary.json) retains the complete evidence. The [expanded run](transition-trace/expanded/summary.json) also traverses the process trace and checks all six operation results inside the timer. The conventional implementations meet the same business contract without building process evidence. Each schedule measured 55,296 orders on Linux with PostgreSQL 17.10, including the guarded SQL control. Percentages are medians of 36 within-round ratios across three trials. Separate arm medians can give a different comparison. Higher orders/s is better.

| Workload | Control | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Ordinary, single | Npgsql | −17.3% | −14.0% | −2.7% | +12.0% | +76.4% |
| Ordinary, eight independent SKUs | Npgsql | −7.3% | −13.6% | −5.6% | +14.3% | +79.5% |
| Ordinary, eight sharing one SKU | Npgsql | −21.2% | −16.5% | −14.1% | +21.3% | +88.0% |
| Ordinary, single | EF Core | −8.4% | −11.4% | −8.7% | +15.8% | −64.2% |
| Ordinary, eight independent SKUs | EF Core | −10.1% | −4.0% | −8.8% | +7.1% | −63.2% |
| Ordinary, eight sharing one SKU | EF Core | −7.1% | −4.9% | −6.2% | +7.2% | −64.0% |
| Expanded, eight sharing one SKU | Npgsql | −15.6% | −18.3% | −11.9% | +21.5% | +120.8% |
| Expanded, eight sharing one SKU | EF Core | −5.9% | −4.6% | −3.0% | +5.6% | −57.7% |

For the shared SKU, ordinary median bytes/order were 25,583 for Cohesive, 13,615 for raw Npgsql and 71,105 for EF Core. Expanded access took 30,059 bytes for Cohesive. The allocation ratios to Npgsql moved from 1.93× to **1.88×** ordinary and from 2.26× to **2.21×** expanded across runs. The SDK retained the inventory debit, dependent inserts, checked primary keys, revision handoff and transaction boundary. Replay tests compare the captured SQL commands against both previous schedules.

### Matched transition libraries

The [first pass](transition-trace/paired/summary.json) and [repeat](transition-trace/repeat/summary.json) exchange only `Cohesive.Transitions.dll` on a common driver and dependencies. Each launch duplicates one revision and rotates all six permutations of three workers. The next launch reverses which revision is duplicated. We combine each reversed pair geometrically, then take the median over 12 pairs (55,296 orders). Pooled p99 uses all 768 requests per worker per launch.

| Candidate vs 13ff2f50 | First pass | Repeat | [Combined](transition-trace/combined.json) | Favorable pairs |
|---|---:|---:|---:|---:|
| Bytes/order | −1.9% | −2.5% | **−2.3%** | 12/12 |
| Orders/s | −2.4% | +7.1% | −1.4% | 5/12 |
| Pooled p99 | −7.6% | −7.7% | −7.7% | 9/12 |
| Batch p50 | −1.8% | −2.4% | −1.8% | 9/12 |
| Batch p99 | +0.7% | −0.7% | +0.7% | 5/12 |

Every pair allocated less, saving between 1.0% and 3.1%. No matched order required a retry. Throughput changed direction between passes. The median spread between identical workers was 11.5% and 12.6% for orders/s, 16.5% and 24.6% for pooled p99 and 1.3% and 1.2% for allocations. The allocation saving was repeatable. The timing results leave room for a small regression or improvement relative to the previous SDK, especially given the difference between pooled and per-batch p99.

Replay the profiles and all 165,888 timed orders with the command below. For fresh collection add `--sdk /path/to/cohesive --work /new/output/directory` with both pinned commits available. The collector uses separate SDK exports for instrumentation and uninstrumented timing.

```sh
python3 -m cohesive_evals.order_allocations benchmarks/order-fulfillment/probes/order-placement --study transition-trace
```

## Reducing process activation allocations

[SDK 13ff2f50](https://github.com/cohesivesystems/cohesive/commit/13ff2f5008595a4a04c0841c166525a0880862eb) cuts the cost of preparing an order placement and publishing its operation results. It retains the same verified primary-key policy, dependent SQL writes, revision handoff and rollback rules as [56d9223a](https://github.com/cohesivesystems/cohesive/commit/56d9223a540880cfec4b7dce818f2075cddbd657). No trace event, operation value or authorization check was removed.

### Where the extra bytes went

In the earlier [ordinary run](result/ordinary/summary.json), eight clients sharing one SKU allocated 2.09× as much per placement as hand-written Npgsql. We profiled both arms on each SDK using [marked Linux batches](activation/report.patch) of 16,384 placements with a single initial inventory read and 16,383 handoffs each. The largest positive difference was in the process runtime. Cohesive spent substantially less inside Npgsql because it used one write command for the debit and three inserts.

| Bytes per placement | [Prior](activation/before/summary.json) | [New](activation/after/summary.json) |
|---|---:|---:|
| Cohesive process counter | 28,497 | 26,301 |
| Raw Npgsql process counter | 13,736 | 13,688 |
| Difference | 14,762 | 12,613 |
| Process frames, sampled difference | +10,508 | +8,270 |
| Transition frames, sampled difference | +6,135 | +6,330 |
| Npgsql frames, sampled difference | −9,284 | −9,147 |

Frame differences subtract the control's weighted EventPipe samples using the nearest identified allocation frame. They are estimates and the table shows only selected namespaces. Total tick weights were within 0.9% of the independent allocation counters in each arm. Reprocessing the new traces with the prior analyzer binary reproduced every allocation site and weight.

### Isolating setup and evidence

A [synchronous fixture](activation/meter-driver.patch) runs the compiled process and four real transitions with two fixed read results. The [instrumented SDK exports](activation/meter.patch) record thread allocation deltas within the executor. The fixture requires synchronous completion, measures the full placement, then checks six operations and the terminal event outside the counters. A digest covers the serialized decision evidence and the operation map sorted by node ID. All 32 digests matched. These are medians of 16 calls per build on .NET 10.0.13, macOS arm64, after 2,048 warmups. One prior call reached 21,776 bytes and remains in the archive.

| Bytes per placement | [Prior](activation/before-meter/counters.json) | [New](activation/after-meter/counters.json) | Saved |
|---|---:|---:|---:|
| Activation request | 888 | 88 | 800 |
| Initial continuation and root token | 1,080 | 560 | 520 |
| Host, six observations and publication | 1,056 | 592 | 464 |
| Deadline and scoped context | 464 | 256 | 208 |
| Other work, by difference | 14,112 | 13,952 | 160 |
| **Whole synchronous placement** | **17,600** | **15,448** | **2,152** |

The largest avoidable cost was grouping and sorting empty admission and child cancellation collections. Empty and singleton arrays now pass through after validation. Larger collections retain duplicate, conflict and ordering checks. Process identities still use the v1 length-prefixed UTF-8 representation and SHA-256. Short inputs use bounded stack storage, with a heap buffer for larger inputs. The executor freezes one invocation-local immutable dictionary builder and keeps the failed-read retry and unconfirmed-write rules. A timeout still applies without caller cancellation. Fork and partition counters are allocated on first use.

### Native placement results

The [ordinary schedule](activation/ordinary/summary.json) exercised the production SDK through committed readback, with no allocation profiler attached. The [expanded schedule](activation/expanded/summary.json) also traversed every successful process trace and checked all six operation results inside the timer. Both retain the complete evidence. The conventional implementations fulfill the business contract without producing process evidence. Each percentage is the median of 36 within-round ratios over three Linux trials with PostgreSQL 17.10. Higher orders/s is better.

| Access and workload | Control | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Ordinary, single | Npgsql | −13.4% | −7.2% | +1.8% | +4.2% | +80.8% |
| Ordinary, eight independent SKUs | Npgsql | ≈0% | −14.1% | −7.5% | +17.8% | +84.0% |
| Ordinary, eight sharing one SKU | Npgsql | −18.5% | −17.9% | −15.1% | +20.3% | +92.9% |
| Ordinary, single | EF Core | −9.0% | −7.8% | −8.7% | +9.5% | −63.4% |
| Ordinary, eight independent SKUs | EF Core | −9.3% | −5.4% | −13.3% | +8.9% | −62.4% |
| Ordinary, eight sharing one SKU | EF Core | −9.7% | −4.5% | −13.6% | +10.2% | −63.1% |
| Expanded, eight sharing one SKU | Npgsql | −21.9% | −19.1% | −14.6% | +25.5% | +125.6% |
| Expanded, eight sharing one SKU | EF Core | −8.2% | −7.8% | −11.1% | +9.9% | −56.8% |

The shared-SKU allocation ratio to raw Npgsql fell from **2.09× to 1.93×** with ordinary access and from **2.41× to 2.26×** with expanded access. Median ordinary bytes/order were 26,222 for Cohesive, 13,594 for Npgsql and 71,127 for EF. The expanded SDK median was 30,702 bytes. Other containers were active and absolute throughput fell across all arms compared with the previous session. The relative results above describe this run. Use the matched workers below to compare SDK revisions.

### Matched process libraries

The [worker](activation/primary-worker.patch) keeps the verified primary-key policy. It uses a common driver and baseline dependencies with only `Cohesive.Processes.dll` exchanged between the two uninstrumented SDK builds used for profiling. Each launch has three workers, two with one revision and one with the other. A second launch reverses the roles. Each launch rotates through all six worker permutations against a freshly reset fixture. The [first pass](activation/paired/summary.json) and [repeat](activation/repeat/summary.json) give 12 matched launch pairs across 55,296 measured orders.

| Candidate vs 56d9223a | First pass | Repeat | [Combined](activation/combined.json) | Favorable pairs |
|---|---:|---:|---:|---:|
| Bytes/order | −7.5% | −7.5% | **−7.5%** | 12/12 |
| Orders/s | −0.9% | +5.3% | +4.2% | 8/12 |
| Pooled p99 | +4.4% | −4.2% | −1.3% | 7/12 |
| Batch p50 | +1.8% | −6.3% | −3.1% | 7/12 |
| Batch p99 | +0.8% | −2.9% | −0.4% | 6/12 |

Every matched pair saved between 6.3% and 8.4% in allocations. The median difference between duplicate workers on the same build was 1.0% and 1.4% for allocations, 7.7% and 21.1% for throughput, and 28.3% and 20.5% for pooled p99 across the two passes. Timing moved in opposite directions between passes. These data show no consistent timing regression, and they do not establish a speedup over the previous SDK. All matched placements completed without stale retries.

### Reproduce the activation comparison

The archive contains 165,888 timed placements plus 65,536 separately profiled orders. Both timing schedules verified the independent failure and rollback fixtures. The matched workers use the same binaries across both passes. Profiles retain aggregate sites and process counters, with the analyzer source and build hashes recorded separately. Replay from the evaluation repository root with the following command.

```sh
python3 -m cohesive_evals.order_allocations benchmarks/order-fulfillment/probes/order-placement --study activation
```

Add `--sdk /path/to/cohesive --work /fresh/directory` to collect from the pinned commits with .NET 10 and Docker. The synchronous counters run on the host. Native timings and marked profiles run in Linux.

## Confirming the write through the final insert

[SDK 56d9223a](https://github.com/cohesivesystems/cohesive/commit/56d9223a540880cfec4b7dce818f2075cddbd657) reduced the shared-SKU write gap to EF Core. With stock Npgsql the [new command profile](result/profile/summary.json) measured **+8.0 µs per order** (trial medians +6.5, +8.7, +7.2), compared with [the earlier +41.9 µs](primary/profile/summary.json). These are separate runs. The paired experiment below measures the change directly.

### What took the time

On [121f555d](https://github.com/cohesivesystems/cohesive/commit/121f555d48c9f016d277536ba5447449456a5b82), the provider spent the extra time **waiting for the response**. The [Npgsql clocks](result/summary.json) cover the third command, after both locking reads. This command contains the entire write for Cohesive and EF Core. Raw Npgsql issues four individual writes, so its third command alone is excluded from this comparison.

| Paired difference in µs/order | Activity | Socket read posted to resumed | Resumed to activity end | Provider entry to activity end |
|---|---:|---:|---:|---:|
| Prior SDK vs EF Core | +31.8 | +35.0 | −0.9 | +21.6 |
| Prior SDK vs EF Core, inline completions | +30.0 | +34.1 | −1.3 | +13.6 |
| Final insert count vs prior scalar, same process | −59.7 | −52.3 | −3.4 | −59.2 |

Each column is a separate median of 36 paired differences of 128-order means. Activity begins after some provider setup. The receive interval includes PostgreSQL, socket delivery and scheduling. Only 4 of 4,608 SDK writes resumed on a different managed thread in the default run. Forcing inline completions removed those switches and left almost the same gap. Processing the response was already slightly faster than EF Core. The SDK keeps the asynchronous provider path and existing socket settings.

In a separate [PostgreSQL protocol log](result/protocol.json.gz), mean Execute duration fell from **69.0 to 42.9 µs** across 1,795 logged executions per SDK arm. Mean Bind fell from 17.3 to 14.4 µs. The sum of EF's four mean Execute durations was 36.0 µs. These server observations include setup checks, warmups and logging overhead. They show a substantial server contribution. They cannot be subtracted from another run's socket clock to price the network or the continuation.

### How the chain stays atomic

Only the verified primary-key mode changes. The locked update still feeds the order, reservation and outbox inserts in sequence. Each step consumes its predecessor's returned row. The last insert now supplies the affected-row count through `ExecuteNonQueryAsync`, eliminating the four prefix counts and the scalar result row. A count of one proves that every predecessor succeeded provisionally. Zero is valid only with a staged update and reports the lost revision fence. Unexpected counts fail the operation.

This relies on the existing admission checks for stable tables without user triggers or rules and immediate, unambiguous primary keys. An exact primary-key violation still identifies the failing transition. The reducer gets the provisional prefix and failure, and the transaction rolls back. The guarded policy still needs its prefix counts because it can skip an insert. Sequential execution remains the default. [Native SDK tests](https://github.com/cohesivesystems/cohesive/blob/56d9223a540880cfec4b7dce818f2075cddbd657/src/Cohesive.Tests/Postgres/PostgresAtomicProcessTests.cs) compare serialized decision evidence and operation values with sequential execution, including conflicts and chains without a parent update.

### End-to-end order placement

Direct Linux under Docker Desktop, PostgreSQL 17.10, three trials per schedule. Results are medians of 36 within-round ratios. Higher orders/s is better. CPU is application CPU and each p99 covers 128 placements. Every arm checks the committed order, inventory, reservation and outbox. The expanded run also traverses the SDK trace and checks all six completed operations.

| [Published SDK, ordinary](result/ordinary/summary.json) | Control | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Single client | EF Core | −5.5% | −4.0% | −4.8% | +5.4% | −60.5% |
| Eight independent SKUs | EF Core | −10.8% | −5.4% | −15.3% | +8.3% | −59.5% |
| Eight sharing one SKU | EF Core | −7.8% | −6.5% | −4.6% | +7.9% | −60.1% |
| Single client | Npgsql | −19.7% | −10.1% | +5.4% | +8.0% | +94.8% |
| Eight independent SKUs | Npgsql | −11.7% | −16.3% | −8.0% | +17.4% | +97.8% |
| Eight sharing one SKU | Npgsql | −26.2% | −22.2% | −0.9% | +25.8% | +108.7% |

With [expanded evidence access](result/expanded/summary.json), shared-SKU throughput was 6.4% above EF Core, p99 was 6.1% lower and allocations were 53.9% lower. Relative to raw Npgsql, throughput was 24.2% higher and allocations were 141.2% higher. Single-client p99 remained higher than raw Npgsql (+8.4%).

The [paired control](result/tag-sdk.patch) adds a bind-time switch to the prior SDK for measurement only. Both arms use the same verified keys, transactions, connection settings and stock provider. Replay checks the SQL against both published SDKs. The `guarded` arm of the published comparison is the older conflict policy, separate from this `scalar` control.

| Final count vs scalar | p50 | p99 | Orders/s | Throughput wins |
|---|---:|---:|---:|---:|
| [Ordinary](result/pair/ordinary/summary.json), single | −4.1% | −6.3% | +5.4% | 24/36 |
| Ordinary, independent | −3.0% | −7.3% | +3.8% | 23/36 |
| Ordinary, shared | −6.4% | −8.6% | +8.6% | 26/36 |
| [Expanded](result/pair/expanded/summary.json), single | −3.9% | −2.8% | +3.9% | 22/36 |
| Expanded, independent | −2.9% | −7.2% | +3.5% | 25/36 |
| Expanded, shared | −5.7% | −2.4% | +4.4% | 20/36 |

Shared throughput trial changes were +2.7%, +18.1%, +6.7% ordinary and −6.8%, +10.0%, +3.2% expanded. The latter is less consistent. Allocations changed by less than 0.3% in every pairing. The instrumented A/B write won 35 of 36 rounds and its receive interval won all 36. Instrumentation changes absolute timings, so use the stock runs for end-to-end comparisons.

### Replay the write response study

The archives cover 294,912 measured placements across eight schedules, excluding the separate protocol log. Run from the evaluation repository root. Add `--sdk /path/to/cohesive --work /fresh/directory` to each command separately for new native data. Use a different output directory per command. Only the response diagnostics rebuild the pinned Npgsql source.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3 -m cohesive_evals.order_batching "$probe" --study result
python3 -m cohesive_evals.order_batching "$probe" --study result-commands
python3 -m cohesive_evals.order_batching "$probe" --study result-pair
python3 -m cohesive_evals.order_write_response "$probe"
```

## Verified primary keys for order placement

[SDK 121f555d](https://github.com/cohesivesystems/cohesive/commit/121f555d48c9f016d277536ba5447449456a5b82) keeps the locked update and three dependent inserts in one statement. **Speculative insertion for `ON CONFLICT DO NOTHING` was the largest avoidable server cost.** The dependency chain is what prevents a failed stock fence from creating any children. We kept it.

### Where the write time went

The previous [profile](locked/after/profile/summary.json) measured a 48.2 µs/order write gap to EF Core. In a separate diagnostic run of that executable, [PostgreSQL counters and sampled plans](primary/plans/prior.json.gz) showed 53.1 µs of execution for the SDK write versus 26.1 µs across EF's four statements. Mean planning cost per call, including reuse, was 2.4 vs 0.6 µs. The plan showed three conflict arbiters, three predecessor scans and four prefix counts.

The [server-only comparison](primary/plans/server.json) prepared the captured statement and three diagnostic variants on one backend. Each used 128 successful writes per round, a fresh locked `xmin`, fixed synthetic post-update values, the fixture tables and a forced generic plan. We rotated the four arms for two warmups and 12 measured rounds. This isolates write SQL on the success path. The unlinked variant would violate the conflict contract in production.

| Prepared statement | Median execution µs/order | Buffer hits/order | WAL bytes/order |
|---|---:|---:|---:|
| Original | 38.15 | 16.25 | 722 |
| Ordinary inserts with dependencies | 19.31 | 10.23 | 578 |
| Ordinary inserts without dependencies | 19.23 | 10.23 | 578 |
| Ordinary inserts with reverse prefix lookup | 18.38 | 10.23 | 578 |

Removing speculative conflict handling saved 19.4 µs in the median paired round and won all 12. Removing dependencies or replacing the counts changed the paired median by less than 1 µs each. The SDK retains both the dependencies and the counts.

In the [new server profile](primary/plans/summary.json), average PostgreSQL execution was **41.8 µs with conflict guards, 24.5 µs with verified keys and 22.3 µs for EF**. Planning added 3.6, 2.6 and 0.7 µs respectively. [Sampled plans and raw counters](primary/plans/final.json.gz) cover both SDK modes in the same run.

In [three instrumented native trials](primary/profile/summary.json), the old policy's write gap was 71.0 µs in this run and the new policy's was 41.9 µs. Combining matched rounds directly, the new write saved **26.9 µs** (32/36 wins, trial savings of 31.3, 19.5 and 29.4 µs). The two SDK arms and EF each used two locked reads and one write dispatch. The EF dispatch contains four SQL statements. These Npgsql activity durations include provider, network, scheduling and server work. They come from separate executions from the server diagnostics, so subtracting one from the other cannot identify the client cost.

### Correctness boundary

The [driver](primary/primary.patch) selects `LockedUpdateAndPrimaryKeyCreations` or the previous `LockedUpdateAndCreations` on the same SDK. The new mode checks the actual primary-key names on first use per batch, outside the warmed measurements. It requires stable schema-qualified ordinary creation tables, an immediate primary key on the mapped identity and partition, no other unique or exclusion index, and no rules or user triggers. Drain and rebind around DDL. The independence and authorization requirements below still apply. The sequential default is unchanged.

For example, a duplicate reservation aborts the transaction. Only a direct 23505 matching the verified schema, table and index is recognized. The predecessor rows prove the debit and order succeeded provisionally. The reducer receives that prefix and the reservation conflict, with no outbox success. SQL faults remain interruptions. SDK tests compare serialized decision evidence and per-operation values with sequential execution, exercise suppressed updates and both conflict positions, and reject ambiguous uniqueness and unrelated constraint failures.

### Matched native results

Three Linux trials per schedule with PostgreSQL 17.10 under Docker Desktop used the same [fixture](matrix/Fixture.cs), handoff, EF Core and hand-written Npgsql as the study below. Each entry is the median of 36 within-round ratios, new SDK relative to the control. Higher orders/s is better. CPU covers the application process. Each p99 covers 128 orders.

| [Ordinary trace](primary/ordinary/summary.json) | Control | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Single client | Previous SDK policy | −0.2% | −3.5% | −10.2% | +3.8% | 0.0% |
| Eight independent SKUs | Previous SDK policy | −1.1% | −3.0% | +0.6% | +2.7% | 0.0% |
| Eight sharing one SKU | Previous SDK policy | −2.9% | −9.4% | +0.3% | +9.1% | 0.0% |
| Single client | EF Core | −7.9% | −3.3% | −0.7% | +2.8% | −60.4% |
| Eight independent SKUs | EF Core | −8.7% | −0.6% | −3.7% | +3.5% | −59.5% |
| Eight sharing one SKU | EF Core | −6.9% | −2.7% | −5.3% | +2.7% | −60.0% |
| Single client | Npgsql | −17.6% | −3.3% | −0.9% | +3.9% | +95.2% |
| Eight independent SKUs | Npgsql | −8.6% | −11.8% | +7.6% | +13.6% | +97.9% |
| Eight sharing one SKU | Npgsql | −21.0% | −14.4% | +5.5% | +13.7% | +109.1% |

Shared throughput won 26/36 rounds over the previous policy (+8.4%, +11.7%, +3.6% by trial). Its p99 split 18/36. The old policy trailed EF by 4.9% in this schedule. The new policy won 20/36 against EF (+2.7%, +10.3%, −2.4% by trial), consistent with near parity. Median allocation was 28,441 B/order against 28,443 for the previous policy, 71,138 for EF and 13,603 for raw Npgsql. The raw driver retains a tail latency and allocation advantage on the shared key.

| [Expanded trace](primary/expanded/summary.json) vs previous policy | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Single client | −0.2% | −3.8% | −3.3% | +3.9% | 0.0% |
| Eight independent SKUs | −0.1% | −3.1% | −4.0% | +4.1% | 0.0% |
| Eight sharing one SKU | +0.1% | −5.0% | +1.3% | +3.3% | 0.0% |

Both SDK policies retain the complete trace. Expanding and checking all six operations inside the timer gave shared throughput gains of 4.3%, 2.8% and 3.7% by trial (23/36 rounds). Expanded throughput was +0.6% vs EF and +7.5% vs raw Npgsql. Neither conventional implementation builds a process trace. Tail differences between SDK modes are inconclusive. Each shared arm used 4,572 revision handoffs per schedule with zero retries.

The [ordinary](primary/ordinary/inputs.json) and [expanded](primary/expanded/inputs.json) schedules each include 55,296 measured placements. The [command profile](primary/profile/inputs.json) adds 18,432, for 129,024 verified placements. These totals exclude the separate server diagnostics, synthetic SQL and warmups.

### Replay and collection

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_batching "$probe" --study commands
python3.13 -B -m cohesive_evals.order_batching "$probe" --study primary
python3.13 -B -m cohesive_evals.order_write_plans "$probe"
```

For new runs, collect `after` (previous instrumented driver), `commands` and `primary` using the first command with the appropriate study and `--sdk /path/to/cohesive --work "/tmp/fresh-$study"`. Then add `--collect /tmp/fresh-plans /tmp/fresh-after /tmp/fresh-commands` to the last command. Use new directories. Server diagnostics use `pg_stat_statements` with planning enabled and a 1.5% `auto_explain` sample. Counters include setup checks, warmups and the post-run SQL probe. The plan samples identify executed shapes. Timing comparisons use all matching counters. These diagnostics are separate from the headline trials.

## Combining the locked update with creates

With eight clients sharing one SKU, the previous creation-only policy trailed EF Core by 18.8% in the earlier study below. In the new [matched run](locked/ordinary/summary.json) it trailed by 19.9%. Combining the locked stock debit and the three creates cut that gap to **5.9%**. Throughput improved 11.3% against the previous policy on the same SDK, winning 31/36 rounds (+13.5%, +25.6% and +9.9% by trial).

### Where the time went

The [initial profile](locked/before/profile/summary.json) on [7bed98c3](https://github.com/cohesivesystems/cohesive/commit/7bed98c3ba68e29b9bc06819ad0f1566d9fb5775) found the largest cost in the **two write commands**. They took 115.2 µs/order longer than EF's single write command (35/36 rounds). The two locking reads were 11.4 µs faster, the rest of the transaction was 53.7 µs faster and time outside it was 1.9 µs higher.

The [follow-up profile](locked/after/profile/summary.json) on [a749c979](https://github.com/cohesivesystems/cohesive/commit/a749c9799e0a891d3e3c50cda731a130e8833e02) interleaves both policies. Excess write time over EF was 103.5 µs with separate debit and 48.2 µs with combined writes. Directly paired, combining saved **52.4 µs/order** in write commands (33/36 rounds, trial savings of 50.8, 53.5 and 55.1 µs). The locking reads saved 1.4 µs, other transaction work 29.5 µs and the full serialized cycle 84.5 µs. The combined write was still slower than EF in 35/36 rounds.

These separate [instrumented builds](locked/profile.patch) time Npgsql activities inside each store's commit method. The shared-key gate serializes commits, so we divide summed durations by 128 orders without adding overlapping client waits. Commands include provider, network, PostgreSQL and scheduling time. The first two lock stock and order, followed by writes. The transaction residual includes transaction control and application work. Each delta is a median of paired differences and need not add to the median total. The throughput runs below collect SQL separately outside timing. Per transaction, the combined SDK and EF each issue three commands, the prior policy four and hand-written Npgsql six, excluding transaction control and the outside reads.

### Atomicity and evidence

The [driver](locked/locked.patch) opts into `PostgresAtomicWriteMode.LockedUpdateAndCreations`. The reducer branches on the applied transition while the transaction retains the stock lock. The revision-checked update supplies the first row of the dependent SQL chain. A lost update prevents every insert. A duplicate stops later creates, preserves the successful prefix in the execution evidence and rolls back the transaction. Pending updates flush before a read, incompatible write or completion. The SDK tests compare serialized evidence and operation values with sequential execution.

Use this policy only where independent writes can share a single statement snapshot and authorization is pure and repeatable. Preflight may inspect operations beyond a conflict. Keep sequential execution where triggers, constraints or authorization require visibility of earlier writes. The default remains sequential.

### Matched results on a749c979

All entries are medians of 36 within-round ratios, combined SDK relative to the control. Higher orders/s is better. CPU measures the Linux application process including the provider and runtime, excluding PostgreSQL. Each p99 is over 128 orders.

| [Ordinary trace](locked/ordinary/summary.json) | Control | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Single client | Creates only | −10.7% | −5.0% | −3.2% | +4.2% | −2.6% |
| Eight independent SKUs | Creates only | −9.0% | −8.2% | −4.6% | +8.6% | −3.0% |
| Eight sharing one SKU | Creates only | −16.8% | −12.5% | −6.4% | +11.3% | −2.7% |
| Single client | EF Core | −2.1% | +7.0% | +5.0% | −6.4% | −60.4% |
| Eight independent SKUs | EF Core | −9.2% | +2.9% | −4.2% | +2.0% | −59.5% |
| Eight sharing one SKU | EF Core | −7.0% | +7.0% | −1.6% | −5.9% | −60.0% |
| Single client | Npgsql | −17.9% | −4.2% | +8.7% | +0.4% | +95.1% |
| Eight independent SKUs | Npgsql | −9.3% | −9.4% | +6.1% | +7.1% | +97.9% |
| Eight sharing one SKU | Npgsql | −20.9% | −6.4% | +2.8% | +4.9% | +108.9% |

Shared-SKU median allocation was 28,441 B/order against 29,221 for creates only, 71,168 for EF and 13,616 for Npgsql. The shared throughput lead over Npgsql varied by trial (+13.4%, +7.5%, −2.6%, 21/36 wins). Independent-SKU throughput was close to EF (20/36 wins). Treat small differences cautiously on this local Docker Desktop host.

| [Expanded trace](locked/expanded/summary.json) vs creates only | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Single client | −12.5% | −7.5% | −2.9% | +6.8% | −2.3% |
| Eight independent SKUs | −9.5% | −7.4% | −3.4% | +6.5% | −2.6% |
| Eight sharing one SKU | −16.6% | −13.5% | −7.2% | +16.9% | −2.3% |

Both SDK modes retain the complete trace. Expanding and checking all six successful operations inside the timer gave 32/36 shared throughput wins against creates only. With expansion the combined SDK trailed EF by 5.2% and led Npgsql by 13.5% in shared throughput. The conventional implementations check the business contract without producing process evidence.

### Replaying the combined write study

The [ordinary](locked/ordinary/inputs.json) and [expanded](locked/expanded/inputs.json) schedules each cover 55,296 timed orders across three trials, two warmups and 12 measured rounds per trial in balanced four-arm order. Each shared-SKU arm recorded 4,572 handoffs and zero retries per schedule. The [fixture](matrix/Fixture.cs) checks all nine behavior cases, committed reads and batch integrity. Two shared-only diagnostic schedules add 18,432 orders each, for 147,456 total. Run from the repository root.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
for study in before locked after
do
    python3.13 -B -m cohesive_evals.order_batching "$probe" --study "$study"
done
```

For fresh collection add `--sdk /path/to/cohesive --work "/tmp/new-combined-$study"` to the command inside the loop. Each output path must be new.

## Ordered PostgreSQL creation batches

On [SDK 7bed98c3](https://github.com/cohesivesystems/cohesive/commit/7bed98c3ba68e29b9bc06819ad0f1566d9fb5775), the stock debit determines whether the process reaches three independent creates. With `batchIndependentCreations: true` those inserts share one PostgreSQL statement. The reservation consumes the order's returned row and the outbox consumes the reservation's. A missing row stops the chain. The reducer observes the successful prefix, records the conflict at its own node and rolls back the transaction. The stock update stays separate because its outcome controls the branch.

Use this opt-in only with independent tables that can share a statement snapshot and pure, repeatable authorization. Preflight can inspect a candidate beyond a conflict. Keep separate statements when triggers, constraints or authorization depend on intermediate writes. A physical error aborts the entire statement without publishing successes from it.

### Matched native results

The [driver](batching/driver.patch) interleaves SDK batching on and off in one executable, hand-written Npgsql 10.0.3 and EF Core 10.0.4 with the Npgsql provider 10.0.3. Each comparison uses the median of 36 within-round ratios. All deltas are batched SDK relative to the indicated control. Positive orders/s is better. CPU is Linux process time across application threads per order, including Npgsql and the runtime, excluding PostgreSQL. The p99 is per 128-order batch.

| [Ordinary trace access](batching/ordinary/summary.json) | Control | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---|---:|---:|---:|---:|---:|
| Single client | Sequential SDK | −16.8% | −7.7% | −7.4% | +8.8% | −3.9% |
| Eight independent SKUs | Sequential SDK | −16.9% | −11.9% | −8.5% | +13.4% | −4.4% |
| Eight sharing one SKU | Sequential SDK | −20.5% | −10.8% | −8.1% | +11.6% | −4.1% |
| Single client | EF Core | +8.9% | +11.6% | +3.8% | −9.8% | −59.4% |
| Eight independent SKUs | EF Core | +1.6% | +6.4% | −3.0% | −4.8% | −58.2% |
| Eight sharing one SKU | EF Core | +11.6% | +30.3% | +6.9% | −18.8% | −58.9% |
| Single client | Npgsql | −10.0% | +3.2% | +12.6% | −3.2% | +100.1% |
| Eight independent SKUs | Npgsql | −1.8% | −5.8% | +14.3% | +3.7% | +104.3% |
| Eight sharing one SKU | Npgsql | −9.8% | +2.6% | +9.4% | −1.9% | +114.6% |

Throughput beat the sequential SDK in 28, 35 and 34 of 36 rounds respectively. All 108 pairs allocated less. The shared-SKU SDK median fell from 30,446 to 29,217 bytes/order, against 71,143 for EF and 13,612 for Npgsql. Every implementation used 4,572 revision handoffs per shared-SKU schedule and zero retries. Relative to raw Npgsql, p99 remains higher in all three workloads.

| [Expanded trace access](batching/expanded/summary.json) vs sequential SDK | CPU/order | p50 | p99 | Orders/s | Bytes/order |
|---|---:|---:|---:|---:|---:|
| Single client | −17.3% | −5.4% | −12.7% | +6.9% | −3.6% |
| Eight independent SKUs | −16.7% | −10.3% | −6.4% | +12.0% | −3.8% |
| Eight sharing one SKU | −16.2% | −4.6% | −1.4% | +4.3% | −3.7% |

Both SDK paths retain execution evidence. The expanded schedule also materializes the full trace and checks six successful operations per placement inside the timer. Shared-SKU p99 won only 19/36 pairs with trial deltas of +7.8%, −5.1% and −8.1%. Treat that small aggregate change as inconclusive. Independent-SKU p99 also varied by trial (+9.5%, −9.1%, −8.7%). Local Docker Desktop load changed during the runs. Compare matched rounds within each schedule.

### Controls and replay

Each schedule uses three fresh Linux processes and PostgreSQL databases, two warmup rounds and 12 timed rounds per trial. A balanced four-arm rotation varies position and predecessor. Each schedule checks 55,296 timed placements including the committed order read. All arms pass the [same independent fixture](matrix/Fixture.cs), including a last-insert collision that must roll back all prior changes, replay, stale input, concurrent duplicates and last-unit races. No HTTP or broker runs in the timer. The conventional stores implement the business contract directly and produce no process trace.

EF uses pooled contexts, compiled read-only queries, two parameterized locking reads, a tracked revision fence and one SaveChangesAsync. An untimed Npgsql activity listener recorded each transaction's commands after the timed batches. The six raw files include SQL for four SDK commands with batching, six without, six for raw Npgsql and three for EF. These counts exclude transaction control, the initial version read and final order read. EF groups all four writes. [Ordinary](batching/ordinary/inputs.json) and [expanded](batching/expanded/inputs.json) manifests identify the same executable and assemblies. A driver build initially omitted the gate revision type and failed before any trials ran. All timed trials from the corrected driver are included.

From the repository root, replay offline or collect in a new directory with the SDK commit available locally.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -m cohesive_evals.order_batching "$probe"
python3.13 -m cohesive_evals.order_batching "$probe" --sdk /path/to/cohesive --work /tmp/new-batch-study
```

## Repeated transition subjects

The order, reservation and outbox transitions used the same ID string but wrapped it three times. Sharing one immutable wrapper per activation saved **152 B/order** in process and **150–151 B/order (0.5%)** in the matched native comparison. Revision handoff retained its p99 and throughput gains.

### Where the extra wrappers came from

The [placement process](matrix/SdkStore.cs) debits one SKU, then uses the same order ID to create the order, reservation and outbox entry. A [host diagnostic](subjects/subjects.patch) recorded the actual inputs to both reads and all four transitions on eight activations per revision, reusing the same input object. It still verified six completed operations, the transition order and the terminal outcome. It rejected any subject wrapper seen in a previous activation.

| Host call | Text | Same string object as | [Old wrapper](subjects/before-subjects/counters.json) | [New wrapper](subjects/after-subjects/counters.json) |
|---|---|---|---:|---:|
| Debit | sku0 | Inventory read key | 1 | 1 |
| Submit | o0 | Order read key | 2 | 2 |
| Hold | o0 | Submit subject | 3 | 2 |
| Enqueue | o0 | Submit subject | 4 | 2 |

The read keys have different contracts from the untyped subjects. Only the two repeated creation subjects were redundant. [SDK 64a1fd60](https://github.com/cohesivesystems/cohesive/commit/64a1fd6043588d7639af539313c4fc28f420a6b7) keeps the most recent concrete string subject on the private activation engine. After evaluating against the current token it can reuse that immutable wrapper if the string reference is identical. A different reference creates a new wrapper even for equal text. Other kinds and states clear the slot. Each host invocation, authorization check, result and trace occurrence remains independent. [Tests](https://github.com/cohesivesystems/cohesive/blob/64a1fd6043588d7639af539313c4fc28f420a6b7/src/Cohesive.Tests/ExecutionKernel/ProcessReferenceInterpreterTests.cs) exercise the identity boundary, a numeric subject, repeat calls and separate activations.

The extra reference costs eight bytes per engine on the measured runtime, including activations without repeated subjects. It can retain one string until the next transition or activation completion. The compiled plan and durable state hold no cache.

### Checking allocation and evidence independently

The [constructor diagnostic](Values.cs.in) recorded identical counts and stacks across eight checked orders on each build, outside timing. Its isolated sizing loop measured 80 bytes per wrapper. The [in-process driver](binary-capabilities/Runtime.cs.in) includes the cost of the engine slot.

| Per successful placement | [d212d2f6](subjects/before-values/counters.json) | [64a1fd60](subjects/after-values/counters.json) |
|---|---:|---:|
| Transition subject wrappers | 4 | 2 |
| Other portable values | 16 | 16 |
| Subject wrapper bytes | 320 | 160 |
| In-process bytes | [17,760](subjects/before-runtime/summary.json) | [17,608](subjects/after-runtime/summary.json) |
| Four transition decisions, bytes | [7,362](subjects/before-transition/summary.json) | [7,362](subjects/after-transition/summary.json) |

The [original](subjects/before-storage/summary.json) and [new](subjects/after-storage/summary.json) serialized transition evidence digests matched, with 17 events across four decisions. The [original process evidence](subjects/before-trace-reads/summary.json) and [new process evidence](subjects/after-trace-reads/summary.json) matched across 128 placements per build. The full trace still contained six completed operations and the terminal event. First access allocated 4,472 bytes, and repeated access zero.

The standalone in-process runs took 25.03 and 30.97 µs per placement during concurrent diagnostic work. The standalone increase did not repeat with [12 alternating launch pairs](subjects/runtime-pairs/summary.json) using one driver and swapping only the process assembly. Median time was 24.17 versus 24.10 µs per order. The median within-pair change was −0.03%, with six of 12 faster. [Every pair](subjects/runtime-pairs/pairs.json) saved 152 B/order.

### Linux allocation profiles

Each accepted pair covered 16,384 SDK and 16,384 C# orders with eight clients sharing one SKU. The first two baseline pairs both recorded two SDK inventory reads and 16,382 handoffs. The gate passes a revision only to a waiting writer. The archived profile check requires exactly one read and 16,383 handoffs per arm. The [first pair](subjects/excluded-before/sdk.json.gz) and [repeat](subjects/excluded-before-repeat/sdk.json.gz) are preserved with their C# controls and excluded from the table. The [regression test](../../../../tests/test_order_placement.py) checks the binaries and reproduces the rejection. With competing diagnostics finished, the same binaries met the required counts. The cause of the extra read was not instrumented.

| Bytes per order | [d212d2f6](subjects/before/summary.json) | [64a1fd60](subjects/after/summary.json) |
|---|---:|---:|
| SDK process counter | 30,633 | 30,460 |
| C# process counter | 13,726 | 13,630 |
| End-to-end excess | 16,907 | 16,830 |
| Sampled excess outside Npgsql | 24,112 | 23,851 |
| Sampled Npgsql difference | −7,163 | −6,980 |
| Sampled portable values, included above | 1,601 | 1,535 |

EventPipe samples covered 100.5–100.8% of process counter totals. The sampled type estimates are approximate. The host identity and constructor probes establish the exact number of wrappers saved.

### Comparing the two SDK versions

The [first wave](subjects/warm/summary.json), [repeat](subjects/repeat/summary.json), [reversed wave](subjects/reversed/summary.json) and [reversed repeat](subjects/reversed-repeat/summary.json) used one driver with stock Npgsql and two socket policies. Within each policy the only change was `Cohesive.Processes.dll`. Each worker reported its loaded library hash. We checked every reused baseline assembly against the [previous native manifest](portable-values/handoff/inputs.json).

Each of 16 launches rotated four warm workers through 32 timed batches of 128 placements each after eight warmup batches. [Combined results](subjects/combined.json) show the median within-launch change. Pooled p99 uses all 4,096 placements per worker in a launch. Batch p99 uses the median of the batch percentiles.

| Matched comparison | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| New vs previous, default | −0.1% | −0.5% | −0.7% | 0.0% | −0.5% |
| New vs previous, inline | −0.4% | +0.5% | −0.6% | +0.9% | −0.5% |
| Inline vs default, new SDK | −9.6% | −8.9% | −11.5% | +14.7% | +2.4% |

Allocations fell in all 32 comparisons. The median within-launch savings were 150 B/order on default sockets and 151 inline. Default pooled p99 fell in eight of 16 launches and throughput increased in eight. Inline pooled p99 fell in nine and throughput increased in 11. Switching from default to inline sockets on the new SDK raised throughput in all 16 launches at an extra 733 B/order. The socket choice is independent of subject reuse.

Assignments mattered. In the first eight launches pooled p99 rose 3.9% on default sockets and 0.8% inline. With the assignments reversed it fell 6.2% and 4.5% respectively.

### Duplicate-worker controls

Each fixed-socket launch used two copies of each build, with one copy of each in an odd startup slot and one in an even slot. We alternated three waves per socket setting. Ratios divide the mean of the two new workers by the mean of the two baseline workers. Spread is the larger value divided by the smaller value minus one for identical builds. Each aggregate reports medians over 12 launch ratios and 24 same-build pairs.

| Duplicate workers | Pooled p99 | P99 spread | Orders/s | Throughput spread | B/order |
|---|---:|---:|---:|---:|---:|
| [Default](subjects/default/summary.json) | −1.0% | 20.3% | −0.3% | 3.6% | −0.5% |
| [Default repeat](subjects/default-repeat/summary.json) | −8.5% | 20.8% | +1.6% | 5.1% | −0.5% |
| [Default confirmation](subjects/default-confirm/summary.json) | +22.4% | 9.9% | −0.3% | 3.0% | −0.5% |
| All 12 default launches | −3.1% | 18.7% | +0.4% | 3.2% | −0.5% |
| [Inline](subjects/inline/summary.json) | +14.0% | 20.5% | +0.5% | 8.9% | −0.5% |
| [Inline repeat](subjects/inline-repeat/summary.json) | +0.4% | 11.5% | −1.5% | 5.3% | −0.5% |
| [Inline confirmation](subjects/inline-confirm/summary.json) | −2.4% | 25.0% | +1.2% | 2.5% | −0.5% |
| All 12 inline launches | +3.3% | 18.4% | +0.1% | 5.3% | −0.5% |

Default pooled p99 fell in six of 12 duplicate launches and inline p99 fell in five. The median change was −3.1% on default sockets and +3.3% inline, compared with same-build spreads of 18.7% and 18.4%. Throughput changed by less than 0.5% in both aggregate controls. The allocation reduction held in all 24 launches. The evidence leaves small timing effects unresolved.

When space ran low, we released temporary build exports and regenerable trace indexes during the default repeat between worker launches. We kept the original traces and all measurements, including that wave, which may have additional filesystem noise.

### Native results against hand-written C#

Each schedule checked 55,296 placements across one client, independent inventory and shared inventory, with both implementations and both gate policies. These are the shared-stock medians with handoff enabled.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](subjects/handoff/summary.json) | 10.18 | 16.13 | 746 | 30,387 | 8.56 | 12.70 | 926 | 13,603 |
| [Default, reversed](subjects/handoff-repeat/summary.json) | 5.80 | 8.42 | 1,302 | 30,394 | 4.92 | 7.61 | 1,515 | 13,622 |
| [Inline](subjects/inline-handoff/summary.json) | 5.16 | 9.24 | 1,348 | 31,128 | 4.44 | 7.54 | 1,636 | 13,857 |
| [Inline, reversed](subjects/inline-handoff-repeat/summary.json) | 4.61 | 6.27 | 1,674 | 31,147 | 3.06 | 5.33 | 2,396 | 13,859 |
| [Full trace, default](subjects/read-handoff/summary.json) | 5.31 | 8.45 | 1,375 | 34,889 | 4.81 | 7.51 | 1,569 | 13,620 |
| [Two groups, default](subjects/handoff-split/summary.json) | 4.50 | 95.44 | 812 | 39,704 | 3.70 | 77.59 | 1,005 | 16,572 |

The following medians of within-round ratios can differ from the ratios of the displayed medians. The first two comparisons measure revision handoff against the ordinary gate on **the same SDK revision**. The last three compare implementations with handoff enabled.

| Schedule | Handoff p99 vs gate | Handoff orders/s vs gate | SDK p99 vs C# | SDK orders/s vs C# | SDK B/order vs C# |
|---|---:|---:|---:|---:|---:|
| Default | −17.4% | +18.3% | +12.8% | −13.3% | 2.23× |
| Default, reversed | −14.2% | +15.4% | +14.7% | −14.9% | 2.23× |
| Inline | −8.1% | +17.1% | +28.3% | −25.0% | 2.25× |
| Inline, reversed | −17.7% | +14.9% | +19.3% | −30.8% | 2.25× |
| Full trace, default | −30.2% | +27.2% | +18.6% | −13.4% | 2.56× |
| Two groups, default | −5.7% | +14.3% | +20.2% | −14.3% | 2.40× |

Handoff won 113 of 144 p99 comparisons and 121 of 144 throughput comparisons across the four standard schedules. It also improved both metrics with complete trace expansion. The SDK allocated 2.23–2.25× as much as C#, compared with 2.24–2.26× in the [previous schedules](#portable-values-in-transition-outcomes). With default sockets, the SDK still had 12.8–14.7% higher p99 and 13.3–14.9% lower throughput than C#.

There were zero shared-stock retries in all single-group runs and 2,335 SDK retries in the two-group run. The [forced stale hint](subjects/force-conflict/inputs.json) was rejected and the fresh retry committed.

Other containers were running on this host. For example, C# throughput ranged from 926 to 1,515 orders/s in the two default schedules. We retained both. Use the same-launch comparisons above to assess the change in the process library. Absolute times across runs are sensitive to host load.

The [replay](../../../../cohesive_evals/order_allocations.py) verifies 331,776 schedule orders, 262,144 matched-worker orders and 393,216 duplicate-worker orders, for **987,136 timed native placements**. The 65,536 accepted profile orders, 65,536 excluded profile orders, 393,216 paired in-process placements, warmups, forced conflict and diagnostic counters are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study subjects
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study subjects --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/subjects"
```

## Portable values in transition outcomes

Reusing four immutable transition results saved **320 bytes per order** in the constructor and database-free measurements. The matched native workers saved **318–319 B/order (1.0%)**. The existing handoff gains held in all four standard schedules. The isolated change had no consistent effect on native pooled p99.

### Constructor attribution

The [constructor diagnostic](Values.cs.in) uses a [disposable SDK hook](values.patch) outside timing. After two warmups it checked eight separate placements on each SDK, including the database rows. All eight placements on each build produced identical constructor stacks and counts. A separate loop measured 80 bytes per wrapper using a prebuilt observation and contract.

| Constructors per placement | [3ca63699](portable-values/before-values/counters.json) | [d212d2f6](portable-values/after-values/counters.json) |
|---|---:|---:|
| Transition subjects | 4 | 4 |
| Literal transition outcomes | 4 | 0 |
| Initial state of created entities | 3 | 3 |
| Prior values and assignments for two patches | 4 | 4 |
| Frame reads | 2 | 2 |
| Point-read keys and results | 4 | 4 |
| Client, repository and process terminal | 3 | 3 |
| **Total wrappers** | **24** | **20** |
| **Total bytes** | **1,920** | **1,600** |

The four transition subjects are derived from the current request. The four successful returns are fixed in the [transition definitions](matrix/SdkStore.cs). Debit returns `Outcome.Placed`, then order creation, reservation and outbox creation each return `true`. The two groups tie for the largest individual constructor site. The returns can share a wrapper without retaining any request data. Every other constructor stack was unchanged.

The [compiled plan](https://github.com/cohesivesystems/cohesive/blob/d212d2f641064a238254ea27ed54b19af52426a6/src/Cohesive.Transitions/Compilation/TransitionCompilation.cs) prepares the result only for constant or typed literal expressions with a known value. The table uses expression identity within the plan, so numerically equal observations of different types stay distinct. This costs a bounded amount of memory per compiled plan. The [interpreter](https://github.com/cohesivesystems/cohesive/blob/d212d2f641064a238254ea27ed54b19af52426a6/src/Cohesive.Transitions/Execution/TransitionReferenceInterpreter.cs) still evaluates the expression, checks capabilities, validates the contract, selects the disposition and records each return. [Regression tests](https://github.com/cohesivesystems/cohesive/blob/d212d2f641064a238254ea27ed54b19af52426a6/src/Cohesive.Tests/ExecutionKernel/TransitionReferenceInterpreterTests.cs) check separate activation evidence and changing input.

### Evidence and independent measurements

The [transition diagnostic](portable-values/before-transition/summary.json) measured 7,682 bytes for the four decisions before and [7,362 after](portable-values/after-transition/summary.json). Projection, construction, typed snapshot, creation validation and frame counters were unchanged. The [transition evidence](portable-values/before-storage/summary.json) and [candidate evidence](portable-values/after-storage/summary.json) produced identical serialized SHA-256 digests across eight deterministic placements per build. All 17 events remained, including four outcome returns. The [full process trace](portable-values/before-trace-reads/summary.json) also matched the [new trace](portable-values/after-trace-reads/summary.json) over 128 orders per SDK, including six completed operations and the terminal event. First access still allocated 4,472 bytes and repeated access zero.

In separate Linux profiles, each SDK and C# worker handled 16,384 orders with eight clients sharing one SKU. Process totals and EventPipe estimates are independent. Sampling coverage was 100.5–100.8%. The constructor diagnostic above gives the exact per-site difference for its fixture.

| B/order | [3ca63699](portable-values/before/summary.json) | [d212d2f6](portable-values/after/summary.json) |
|---|---:|---:|
| Cohesive process counter | 31,052 | 30,761 |
| C# process counter | 13,782 | 13,700 |
| End-to-end excess | 17,270 | 17,060 |
| Sampled excess outside Npgsql | 24,196 | 24,163 |
| Sampled Npgsql difference | −6,877 | −7,065 |
| Sampled portable values, included above | 1,926 | 1,692 |

The [standalone driver](portable-values/before-runtime/summary.json) went from 18,080 to [17,760 B/order](portable-values/after-runtime/summary.json) without PostgreSQL. Timing in these single launches (34.79 and 24.21 µs) overlapped other diagnostics. For a timing comparison we alternated the order of [12 in-process launch pairs](portable-values/runtime-pairs/summary.json) with the same driver and only the transition library changed. The [raw pairs](portable-values/runtime-pairs/pairs.json) measured 28.69 versus 27.10 µs per order. Median within-pair time fell 6.8%, with 11 of 12 pairs faster. All 12 pairs saved 320 B/order.

### Comparing the two SDK versions

The [first wave](portable-values/warm/summary.json), [repeat](portable-values/repeat/summary.json), [reversed wave](portable-values/reversed/summary.json) and [reversed repeat](portable-values/reversed-repeat/summary.json) used one driver with stock Npgsql and two socket policies. Within each policy the only change was `Cohesive.Transitions.dll`. Each worker reported its loaded library hash. We checked every reused baseline assembly against the [previous native manifest](json-conversion/handoff/inputs.json).

Each of 16 launches rotated four warm workers through 32 timed batches of 128 placements each after eight warmup batches. [Combined results](portable-values/combined.json) show the median within-launch change. Pooled p99 uses all 4,096 placements per worker in a launch. Batch p99 uses the median of the batch percentiles.

| Matched comparison | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| New vs previous, default | −0.9% | −0.9% | −1.8% | +1.1% | −1.0% |
| New vs previous, inline | +0.5% | −1.5% | +1.2% | +2.1% | −1.0% |
| Inline vs default, new SDK | −12.5% | −11.0% | −16.1% | +16.9% | +2.4% |

Allocations fell in all 32 comparisons, by a median of 318 B/order on default sockets and 319 inline. Pooled p99 fell in eight of 16 default launches and seven of 16 inline launches. Throughput rose in ten default launches and nine inline. On the new SDK alone, enabling inline completions raised throughput in all 16 launches at an extra 729 B/order. That socket setting is an independent process-wide option.

### Duplicate-worker controls

We used four workers with one socket policy per launch and assigned one copy of each build to each startup parity. We interleaved three waves per socket policy and gave each launch equal weight. Each launch ratio divides the mean of the two new workers by the mean of the two baseline workers. Spread is the larger value divided by the smaller value minus one for identical builds, summarized by the median over both builds and all launches in the row.

| Duplicate workers | Pooled p99 | P99 spread | Orders/s | Throughput spread | B/order |
|---|---:|---:|---:|---:|---:|
| [Default](portable-values/default/summary.json) | −11.6% | 11.4% | +6.2% | 4.5% | −1.0% |
| [Default repeat](portable-values/default-repeat/summary.json) | −3.4% | 13.4% | −0.1% | 2.2% | −1.1% |
| [Default confirmation](portable-values/default-confirm/summary.json) | −7.3% | 19.4% | +2.8% | 4.0% | −1.0% |
| All 12 default launches | −3.4% | 12.9% | +1.7% | 3.5% | −1.0% |
| [Inline](portable-values/inline/summary.json) | +7.7% | 14.0% | −1.2% | 4.6% | −1.0% |
| [Inline repeat](portable-values/inline-repeat/summary.json) | +2.6% | 9.0% | −0.1% | 5.1% | −1.0% |
| [Inline confirmation](portable-values/inline-confirm/summary.json) | −1.2% | 12.8% | +4.0% | 2.8% | −1.0% |
| All 12 inline launches | +3.0% | 11.9% | 0.0% | 4.0% | −1.0% |

The pooled p99 changes were sensitive to worker assignments. In the first eight matched launches the change was −7.0% on default sockets and +4.6% inline. With reversed assignments the changes were +22.4% and −9.4%. In the fixed-socket controls inline p99 rose 3.0%, with six wins in 12 launches and 11.9% median variation between identical builds. The evidence supports the allocation reduction. It leaves small timing changes unresolved.

Disk space was low. Temporary source exports were removed during setup of the full-trace worker and between launches in the default and default confirmation waves. Filesystem activity could have affected timing in those waves. All trials are included.

### Native results against hand-written C#

Each schedule checked 55,296 orders across one client, independent inventory and shared inventory, including both implementations and both gate policies. These are shared-stock medians with revision handoff enabled.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](portable-values/handoff/summary.json) | 4.73 | 7.19 | 1,622 | 30,598 | 3.95 | 6.12 | 1,930 | 13,624 |
| [Default, reversed](portable-values/handoff-repeat/summary.json) | 5.44 | 8.90 | 1,368 | 30,548 | 4.71 | 7.65 | 1,577 | 13,621 |
| [Inline](portable-values/inline-handoff/summary.json) | 4.01 | 5.62 | 1,913 | 31,296 | 2.85 | 4.90 | 2,570 | 13,859 |
| [Inline, reversed](portable-values/inline-handoff-repeat/summary.json) | 4.64 | 6.97 | 1,638 | 31,275 | 3.52 | 5.30 | 2,177 | 13,857 |
| [Full trace, default](portable-values/read-handoff/summary.json) | 4.79 | 6.67 | 1,601 | 35,045 | 4.08 | 5.92 | 1,852 | 13,623 |
| [Two groups, default](portable-values/handoff-split/summary.json) | 2.48 | 46.50 | 1,647 | 39,943 | 2.20 | 41.36 | 1,896 | 16,603 |

The comparisons below use medians of within-round ratios. They can differ from ratios of the displayed medians. The first two columns compare handoff with the ordinary gate on **the same SDK revision**. The last three compare the two implementations with handoff enabled.

| Schedule | Handoff p99 vs gate | Handoff orders/s vs gate | SDK p99 vs C# | SDK orders/s vs C# | SDK B/order vs C# |
|---|---:|---:|---:|---:|---:|
| Default | −18.8% | +19.0% | +12.4% | −12.4% | 2.25× |
| Default, reversed | −11.2% | +17.8% | +16.6% | −13.1% | 2.24× |
| Inline | −18.6% | +20.7% | +14.5% | −22.3% | 2.26× |
| Inline, reversed | −16.2% | +14.6% | +30.4% | −29.0% | 2.26× |
| Full trace, default | −18.1% | +17.6% | +11.1% | −16.3% | 2.57× |
| Two groups, default | −4.5% | +6.5% | +12.8% | −13.3% | 2.41× |

In the four standard schedules, handoff won 107 of 144 p99 comparisons and 116 of 144 throughput comparisons. The SDK allocated 2.24–2.26× as much as C#, down from 2.27–2.28× in the [previous schedules](#observation-json-conversion). With default sockets, p99 remained 12.4–16.6% higher and throughput 12.4–13.1% lower than C#.

No single-group run required a shared-stock retry. With two writer groups the SDK retried 2,304 times. The [forced conflict](portable-values/force-conflict/inputs.json) rejected the stale hint and the fresh retry committed. Reading the complete trace on each request preserved the handoff gains.

The [replay](../../../../cohesive_evals/order_allocations.py) verifies 331,776 schedule orders, 262,144 matched-worker orders and 393,216 duplicate-worker orders, for **987,136 timed native placements**. The 65,536 profiled orders, 393,216 paired in-process placements, warmups, forced conflict and diagnostic counters are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study portable-values
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study portable-values --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/portable-values"
```

## Observation JSON conversion

Reusing the JSON writer and its buffer wrapper saved **672 bytes per order** in four typed decodes. The native comparison measured a **2.1% allocation reduction** with either socket policy. The existing revision handoff continued to improve p99 and throughput. We found no consistent timing change attributable to the writer itself.

### Where the allocation came from

Two [atomic point reads](https://github.com/cohesivesystems/cohesive/blob/3ca6369907768e410b0302b540ff3a8397335561/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs) decode a stock key, an existing stock row and an order key. There is no order row on a successful first placement. The fourth decode reads the [terminal outcome](https://github.com/cohesivesystems/cohesive/blob/3ca6369907768e410b0302b540ff3a8397335561/src/Cohesive.Api.Execution/Services/HostedProcessExecution.cs). All four use the same observation deserializer. Counting deserialization as a fifth site would double count the work.

A [sequential driver](json-conversion/Conversions.cs.in) verified the order and the database after 16 warmups and 128 measured placements per revision on macOS arm64, .NET 10.0.13. The [diagnostic patch](json-conversion/conversion.patch) counted current-thread bytes inside each synchronous decode, then separately repeated the previous algorithm with the same observation, result type, options and byte encoding. Neither the callback nor the repeated decode ran inside the measured interval. Only the first result reached the application.

| Median bytes per successful order | [47733634](json-conversion/before-json/summary.json) | [3ca63699](json-conversion/after-json/summary.json) | Saved |
|---|---:|---:|---:|
| Both point-read keys | 400 | 64 | 336 |
| Stock row | 368 | 200 | 168 |
| Terminal outcome | 168 | 0 | 168 |
| **All four calls** | **936** | **264** | **672** |

The mean including higher-allocation observations was 944 → 270 B/order. In both builds the fresh-writer control spent **544 bytes constructing four `Utf8JsonWriter` instances**, 128 on four buffer wrappers, zero on writing these small inputs, and 264 on CLR deserialization. [Raw baseline](json-conversion/before-json/counters.json) and [candidate](json-conversion/after-json/counters.json) retain every sample.

[SDK 3ca63699](https://github.com/cohesivesystems/cohesive/commit/3ca6369907768e410b0302b540ff3a8397335561) keeps at most one idle writer and buffer wrapper per thread. Renting removes the pair from the idle slot until the synchronous read completes, so a custom converter can safely start another decode. On exit, including partial writes and exceptions, reset releases the writer’s output memory and the buffer returns its cleared byte array to the pool. No result, serializer options or payload bytes are cached. [Tests](https://github.com/cohesivesystems/cohesive/blob/3ca6369907768e410b0302b540ff3a8397335561/src/Cohesive.Tests/Model/ObservationTypedDecodeTests.cs) cover reentry, failure after growth, retained JSON ownership, byte policy and allocation.

### Native allocation profiles

Separate Linux profiles measured 16,384 orders per implementation per SDK revision, with eight clients sharing one SKU. The first three rows use process counters. The remaining rows use signed EventPipe samples attributed to the nearest frame. Coverage was 100.5–100.8%. These are separate estimates.

| Bytes per order | [47733634](json-conversion/before/summary.json) | [3ca63699](json-conversion/after/summary.json) |
|---|---:|---:|
| Cohesive | 31,815 | 31,148 |
| Hand-written C# | 13,674 | 13,780 |
| End-to-end excess | 18,141 | 17,368 |
| Sampled excess outside Npgsql | 25,335 | 24,475 |
| Sampled excess in Npgsql | −7,156 | −7,059 |
| Sampled JSON writers, included above | 586 | 0 |

The provider advantage offsets some of the runtime and adapter costs. No writer allocations appeared in the new sample. Cold threads and nested conversions can still create writers. `PortableValue` led the remaining sampled excess types at about 1,991 B/order. That figure includes values retained in the execution evidence.

Serialized transition evidence matched across eight deterministic placements ([before](json-conversion/before-storage/summary.json), [after](json-conversion/after-storage/summary.json)). Full process traces matched across 128 orders ([before](json-conversion/before-trace-reads/summary.json), [after](json-conversion/after-trace-reads/summary.json)). First access cost 4,472 bytes and repeated access zero.

### Database-free comparison

The [in-process fixture](binary-capabilities/Runtime.cs.in) returns prebuilt read results, so it pays only for the terminal conversion. Allocation fell from [18,248](json-conversion/before-runtime/summary.json) to [18,080 bytes](json-conversion/after-runtime/summary.json), exactly one writer and buffer wrapper. In these two standalone runs the elapsed time rose from 28.28 to 34.20 µs per order. We followed up with [12 alternating launch pairs](json-conversion/runtime-pairs/summary.json) using the same baseline driver and dependencies, swapping only the verified `Cohesive.dll` from the native workers. Each process ran four warmup batches and 16 batches of 1,024 measured orders. [Raw results](json-conversion/runtime-pairs/pairs.json) include both launch orders and library hashes.

In the paired comparison, the new SDK took 27.40 µs versus 27.54 µs for the baseline. The median within-pair change was −0.3%, with seven of 12 pairs faster. The initial timing difference did not reproduce. All 12 pairs saved 168 bytes per placement.

### Matched workers

The [first wave](json-conversion/warm/summary.json), [repeat](json-conversion/repeat/summary.json), [reversed wave](json-conversion/reversed/summary.json) and [reversed repeat](json-conversion/reversed-repeat/summary.json) used one driver and stock Npgsql. We varied only `Cohesive.dll` and the process-wide socket setting. Workers [reported the loaded library hash](state-fields/model.patch). Each launch rotated four workers through eight warmup batches and 32 measured batches of 128 orders. Reversed waves exchanged the library assignments within each socket setting. [Combined results](json-conversion/combined.json) give each launch equal weight. Batch p99 uses the median of each worker’s batch percentiles. Pooled p99 uses all 4,096 placements per worker per launch.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| JSON only, default | −0.9% | +1.8% | −3.8% | +1.6% | −2.1% |
| JSON only, inline | +0.2% | +4.1% | +0.6% | −0.3% | −2.1% |
| Inline only, 3ca63699 | −16.8% | −20.7% | −13.4% | +23.2% | +2.3% |
| Inline only, 47733634 | −18.4% | −22.1% | −18.2% | +26.0% | +2.3% |
| 3ca63699 inline vs 47733634 default | −16.9% | −17.5% | −16.0% | +22.7% | +0.2% |

The isolated change saved **674 B/order with default sockets and about 676 inline**. All 32 allocation comparisons favored the new library. Default pooled p99 fell in nine of 16 launches and throughput rose in ten. Inline pooled p99 was higher in eight of 16 launches. Inline throughput moved from −3.5% in the first eight launches to +1.1% in the eight with reversed assignments. Inline median batch p99 rose in both sets (+4.2% and +4.1%), so we also checked the fixed-socket comparisons below.

On the new SDK, inline completions raised throughput in all 16 launches and reduced pooled p99 in 12. This process-wide opt-in setting added about 725 B/order.

### Fixed socket controls

Each launch used two copies of each SDK, with all four workers on the same socket setting. We divided each candidate pair’s mean by the corresponding baseline pair’s mean. The table shows the median of those ratios. Spread is the median larger-to-smaller ratio minus one for workers on the same build. Each aggregate row includes 12 launch ratios and 24 same-build pairs.

| Duplicate control | Pooled p99 | P99 spread | Orders/s | Throughput spread | B/order |
|---|---:|---:|---:|---:|---:|
| [Default](json-conversion/replicas-default/summary.json) | +1.6% | 13.0% | +0.4% | 6.8% | −2.1% |
| [Default repeat](json-conversion/default-repeat/summary.json) | −15.8% | 16.5% | +3.1% | 1.4% | −2.1% |
| [Default confirmation](json-conversion/default-confirm/summary.json) | +6.0% | 25.8% | −1.2% | 5.9% | −2.1% |
| All 12 default launches | −0.3% | 16.1% | +0.9% | 4.9% | −2.1% |
| [Inline](json-conversion/replicas/summary.json) | +12.6% | 9.5% | −2.4% | 4.5% | −2.1% |
| [Inline repeat](json-conversion/inline-repeat/summary.json) | −3.7% | 20.1% | +4.9% | 4.2% | −2.1% |
| [Inline confirmation](json-conversion/inline-confirm/summary.json) | +5.8% | 26.5% | −4.3% | 7.3% | −2.1% |
| All 12 inline launches | +10.8% | 13.0% | −0.6% | 4.8% | −2.1% |

Default pooled p99 and throughput both moved by less than 1%. Inline pooled p99 increased by 10.8% across the original 12 launches, even though the median batch p99 changed only +0.3% and throughput −0.6%. We kept the complete set. Free disk space ran low during the inline repeat and we removed finished SDK build exports, so that wave also includes possible filesystem noise.

The original control placed both copies of a build in either the first and third startup slots or the second and fourth. Across three waves, candidate pooled p99 was 14.9% lower in the six launches with candidate workers second and fourth, and 22.0% higher in the six with candidate workers first and third. This association alone cannot establish a scheduling cause.

We added 12 inline launches that split each build across those two position groups in every launch. The batch schedule, provider, worker binaries and socket policy remained unchanged. This follow-up was prompted by the observed pattern. It is reported separately from the original comparison.

| Duplicate control | Pooled p99 | P99 spread | Orders/s | Throughput spread | B/order |
|---|---:|---:|---:|---:|---:|
| [Split positions](json-conversion/positions/summary.json) | −7.2% | 8.0% | +0.7% | 8.1% | −2.1% |
| [Split positions repeat](json-conversion/positions-repeat/summary.json) | +7.0% | 25.1% | −0.5% | 6.8% | −2.1% |
| [Split positions confirmation](json-conversion/positions-confirm/summary.json) | −4.5% | 6.8% | +2.9% | 1.9% | −2.1% |
| All 12 split launches | −4.3% | 11.2% | +0.7% | 6.3% | −2.1% |

Across the 12 follow-up launches, pooled p99 fell in seven, with a median change of −4.3%. Median batch p99 fell 4.8% and throughput rose 0.7%. Workers running identical builds differed by 11.2% on pooled p99. The initial increase did not reproduce with split positions. The allocation reduction held across all three layouts. These measurements leave small latency effects unresolved.

### Native results against C#

Each schedule checked 55,296 orders across one client, independent stock and shared stock, both implementations and both gate policies. The table shows shared-stock medians with revision handoff enabled. Percentages use the median of within-round ratios. Dividing the displayed medians can give a different result.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](json-conversion/handoff/summary.json) | 5.98 | 10.17 | 1,179 | 30,877 | 5.09 | 9.72 | 1,446 | 13,626 |
| [Default, reversed](json-conversion/handoff-repeat/summary.json) | 6.39 | 10.42 | 1,164 | 30,866 | 5.65 | 9.84 | 1,349 | 13,619 |
| [Inline](json-conversion/inline-handoff/summary.json) | 4.42 | 7.17 | 1,636 | 31,612 | 3.12 | 5.20 | 2,320 | 13,858 |
| [Inline, reversed](json-conversion/inline-handoff-repeat/summary.json) | 4.40 | 7.87 | 1,622 | 31,610 | 3.24 | 5.78 | 2,261 | 13,858 |
| [Full trace, default](json-conversion/read-handoff/summary.json) | 5.23 | 9.45 | 1,448 | 35,360 | 4.37 | 7.53 | 1,680 | 13,621 |
| [Two groups, default](json-conversion/handoff-split/summary.json) | 2.71 | 55.09 | 1,393 | 40,195 | 2.34 | 45.33 | 1,724 | 16,593 |

In the four standard schedules the SDK allocated **2.27× C# on default sockets and 2.28× inline**, down from 2.32–2.33× in the preceding study. Default p99 remained 11.0–16.2% higher and throughput 11.9–16.2% lower than C#. With both clients inline, the gaps were 28.9–35.6% and 26.1–27.8% respectively.

Against the ordinary SDK gate on the same revision, handoff lowered p99 by **8.5–16.0%** and increased throughput by **11.8–17.2%** across those four schedules. Expanding the full process trace also retained both gains (−2.8% p99 and +10.4% throughput). No single-group run required a shared-stock retry. With two independent writer groups there were 2,304 SDK retries, 0.2% lower p99 and 7.0% higher throughput. The [forced stale hint](json-conversion/force-conflict/inputs.json) was rejected and the fresh retry committed.

[Replay](../../../../cohesive_evals/order_allocations.py) checks 331,776 native schedule orders, 262,144 matched-worker orders and 589,824 duplicate-worker orders. The 393,216 paired in-process placements, 65,536 profiled orders, forced conflict, warmups and allocation counters are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study json-conversion
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study json-conversion --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/json-conversion"
```


## Binary operator capability lookup

The [SDK change](https://github.com/cohesivesystems/cohesive/commit/47733634325e4bf1ce75a890f4a9db174af5f215) eliminated **720 bytes per successful order** in the in-process benchmark. Native workers saved **717–719 B/order (2.2%)**. Default throughput and pooled p99 held steady in duplicate controls. Inline throughput may have a small cost. Revision handoff retained both gains against the ordinary SDK gate.

### What allocates

The [order placement fixture](matrix/SdkStore.cs) checks for missing stock and existing orders, debits inventory, then creates an order, a reservation and an outbox entry. In a disposable build, a [counter](binary-capabilities/operators.patch) recorded the same ten checks on every one of eight successful orders per revision. Equality accounted for four. Inequality, conjunction, greater than, greater than or equal, subtraction and addition accounted for one each.

The [diagnostic](binary-capabilities/Operators.cs.in) then disabled the counter and measured each of the 12 declared binary operators over 16,384 calls after 1,024 warmups on macOS arm64, .NET 10.0.13. It kept the identifier string alive without boxing the capability. Constructing the same validated value from an existing name was a separate control.

| Allocation | [e1a339d4](binary-capabilities/before-operators/counters.json) | [47733634](binary-capabilities/after-operators/counters.json) |
|---|---:|---:|
| Lookup, each known operator | 72 B | 0 B |
| Validate and wrap an existing string | 0 B | 0 B |
| Ten lookups per successful order | 720 B | 0 B |
| [Inventory decision](binary-capabilities/before-transition/counters.json) | 3,905 B | [3,473 B](binary-capabilities/after-transition/counters.json) |
| All four decisions | 8,114 B | 7,682 B |
| All four state projections | 1,840 B | 1,840 B |

[SDK 47733634](https://github.com/cohesivesystems/cohesive/commit/47733634325e4bf1ce75a890f4a9db174af5f215) lets the compiler concatenate the constant prefix and each known suffix. The evaluator still checks permissions on every operation. An undefined operator still includes its signed number in the diagnostic ID, formatted with invariant culture. Six of the ten checks occur in the debit decision, accounting for the 432-byte decrease there. The other four occur in process control flow. These measurements overlap.

### Where the end-to-end gap comes from

Separate Linux EventPipe profiles measured 16,384 shared-stock placements per implementation and revision. The first three rows are process allocation counters. The remaining rows are signed estimates from allocation samples attributed to the nearest frame. Samples covered 100.4–100.8% of counted bytes. Add only rows from the same measurement method.

| Bytes per order | [e1a339d4](binary-capabilities/before/summary.json) | [47733634](binary-capabilities/after/summary.json) |
|---|---:|---:|
| Cohesive | 32,491 | 31,665 |
| Hand-written C# | 13,669 | 13,767 |
| End-to-end excess | 18,822 | 17,898 |
| Sampled excess outside Npgsql | 25,999 | 25,288 |
| Sampled excess in Npgsql | −7,143 | −7,339 |
| Total sampled excess | 18,855 | 17,950 |

The [C# store](matrix/ConventionalStore.cs) creates commands inside the transaction. The [SDK](https://github.com/cohesivesystems/cohesive/blob/47733634325e4bf1ce75a890f4a9db174af5f215/src/adapters/Cohesive.Adapters.Postgres/PostgresEntityCommand.cs) reuses commands for a fixed template. Provider savings narrow the observed gap. The outside-Npgsql subtotal still includes adapters, application and framework work. It cannot isolate the interpreter or attribute the entire provider difference to command reuse. The fresh baseline attributed 982 sampled bytes to strings in `ForBinary`, versus 872 in the [previous profile](transition-updates/after/summary.json). No such samples remained. The direct call counts and matched workers give a better estimate of the actual saving.

The [new profile](binary-capabilities/after/summary.json) also found about 514 bytes of `Utf8JsonWriter` objects per order. Nearest frames were [point reads](https://github.com/cohesivesystems/cohesive/blob/47733634325e4bf1ce75a890f4a9db174af5f215/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs) (221 B), [terminal output](https://github.com/cohesivesystems/cohesive/blob/47733634325e4bf1ce75a890f4a9db174af5f215/src/Cohesive.Api.Execution/Services/HostedProcessExecution.cs) (156 B) and [independent observation conversion](https://github.com/cohesivesystems/cohesive/blob/47733634325e4bf1ce75a890f4a9db174af5f215/src/Cohesive/Model/ObservationValue.cs) (137 B). Even with scalar SQL columns, the SDK writes JSON to a pooled buffer when converting an observation to its CLR type. These samples are included in the totals above.

The serialized transition evidence matched for eight deterministic placements ([before](binary-capabilities/before-storage/summary.json), [after](binary-capabilities/after-storage/summary.json)). The complete process trace matched over 128 orders ([before](binary-capabilities/before-trace-reads/summary.json), [after](binary-capabilities/after-trace-reads/summary.json)). First access allocated 4,472 bytes and repeated access allocated zero.

### Database-free process and transition benchmark

The [in-process driver](binary-capabilities/Runtime.cs.in) uses the generated `Place` model, the ephemeral executor and all four real transition decisions. A fixture host returns prebuilt stock and order-miss observations through synchronously completed `ValueTask`s. It checks operation order, subjects, applied outcomes and the terminal result. The driver rejects suspension so the allocation counter stays on one thread.

The measured path starts with prepared input, includes terminal output decoding and leaves the full process trace unexpanded. It excludes SQL, storage projection, authentication, contention and actual publication. The first inspected placement checks all six operations in the trace and completion records. After four warmup batches, each revision ran 16 batches of 1,024 orders. Results are per-order medians of batch means.

| .NET 10.0.13, macOS arm64 | [e1a339d4](binary-capabilities/before-runtime/summary.json) | [47733634](binary-capabilities/after-runtime/summary.json) |
|---|---:|---:|
| Allocated bytes | 18,968 | 18,248 |
| Elapsed µs | 26.92 | 27.01 |

This independently reproduces the **720-byte reduction (3.8%)**. Each revision used one process. The small elapsed-time difference is inconclusive. For development, rerun this diagnostic on a local SDK commit before paying for the native comparison. The team can use the native schedules to validate changes that affect the database or concurrency and to qualify performance claims.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
work=$(mktemp -d)/runtime
python3.13 -B -m cohesive_evals.order_placement "$probe" --runtime --sdk "$COHESIVE_SDK" --revision HEAD --work "$work"
cat "$work/results/summary.json"
```

### Matched workers

The [first wave](binary-capabilities/warm/summary.json), [repeat](binary-capabilities/repeat/summary.json), [reversed wave](binary-capabilities/reversed/summary.json) and [reversed repeat](binary-capabilities/reversed-repeat/summary.json) used one driver and stock Npgsql. We varied only `Cohesive.dll` and the process-wide socket setting. Workers [reported the loaded library hash](state-fields/model.patch). Each launch rotated four workers through eight warmup batches and 32 measured batches of 128 orders. Reversed waves exchanged the library assignments within each socket setting. [Combined results](binary-capabilities/combined.json) give each launch equal weight. Batch p99 uses the median of each worker’s batch percentiles. Pooled p99 uses all 4,096 placements per worker per launch.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| Lookup only, default | +0.5% | +3.4% | −5.1% | −0.5% | −2.2% |
| Lookup only, inline | +0.2% | +1.9% | +6.4% | −1.9% | −2.2% |
| Inline only, 47733634 | −17.3% | −14.6% | −12.2% | +16.1% | +2.3% |
| Inline only, e1a339d4 | −15.8% | −10.5% | −18.0% | +18.3% | +2.3% |
| 47733634 inline vs e1a339d4 default | −16.7% | −8.6% | −9.8% | +19.4% | +0.0% |

Allocation fell in all 32 comparisons. Median savings were **717 B/order on default sockets and 719 inline**, close to the 720-byte prediction. Default pooled p99 improved in 11 of 16 launches, but median batch p99 rose 3.4%. Inline pooled p99 worsened in 11 of 16 launches. The first eight launches put it 7.0% higher and the eight after worker reversal put it 6.4% higher. Throughput increased in eight default and seven inline comparisons.

On the new SDK, enabling inline completions improved throughput in 15 launches and pooled p99 in 11. The socket setting applies process-wide and costs about 730 B/order. It remains opt-in.

### Fixed socket controls

We repeated the comparison with two copies of each build, all four workers on the same socket setting. Each launch contributed one ratio of the new workers’ mean to the old workers’ mean. The table shows medians across launches. Spread is the median larger-to-smaller ratio minus one within each pair of identical builds. Each aggregate row uses 12 launch ratios and 24 same-build pairs. We added two inline repeats after observing higher inline pooled p99 in the mixed schedule and in the first fixed-socket run.

| Duplicate control | Pooled p99 | P99 spread | Orders/s | Throughput spread | B/order |
|---|---:|---:|---:|---:|---:|
| [Default](binary-capabilities/replicas-default/summary.json) | +6.6% | 6.9% | −0.3% | 3.1% | −2.2% |
| [Default repeat](binary-capabilities/default-repeat/summary.json) | −7.0% | 12.8% | +1.2% | 2.7% | −2.2% |
| [Default confirmation](binary-capabilities/default-confirm/summary.json) | +2.8% | 14.8% | −0.7% | 3.7% | −2.3% |
| All 12 default launches | −0.5% | 12.7% | +0.1% | 3.2% | −2.2% |
| [Inline](binary-capabilities/replicas/summary.json) | +5.0% | 9.5% | −2.8% | 2.8% | −2.2% |
| [Inline repeat](binary-capabilities/inline-repeat/summary.json) | +1.8% | 14.9% | −2.1% | 4.7% | −2.2% |
| [Inline confirmation](binary-capabilities/inline-confirm/summary.json) | +0.1% | 22.3% | −0.1% | 5.8% | −2.2% |
| All 12 inline launches | +0.6% | 13.5% | −2.1% | 4.3% | −2.2% |

Allocation decreased in every control launch. On default sockets the changes in pooled p99 and throughput were small compared with the typical spread between identical workers. Inline pooled p99 moved from +5.0% in the first control to +1.8% and +0.1% in the repeats. The larger p99 increase in the mixed schedule did not reproduce at that magnitude. Inline throughput was lower in eight of 12 control launches. Both the mixed and fixed comparisons suggest a possible cost near 2%. Same-build spread describes variation and cannot establish equivalence.

### Native results against C#

Each schedule checked 55,296 orders across one client, independent stock and shared stock, both implementations and both gate policies. The table gives shared-stock medians with handoff enabled. Percentages use the median of within-round ratios, so dividing the displayed medians can give a different result.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](binary-capabilities/handoff/summary.json) | 5.29 | 8.39 | 1,407 | 31,564 | 4.66 | 6.43 | 1,639 | 13,616 |
| [Default, reversed](binary-capabilities/handoff-repeat/summary.json) | 4.65 | 6.57 | 1,659 | 31,576 | 3.55 | 5.63 | 2,109 | 13,623 |
| [Inline](binary-capabilities/inline-handoff/summary.json) | 6.48 | 10.74 | 1,146 | 32,291 | 4.49 | 8.13 | 1,516 | 13,859 |
| [Inline, reversed](binary-capabilities/inline-handoff-repeat/summary.json) | 4.47 | 6.89 | 1,703 | 32,289 | 3.50 | 6.00 | 2,113 | 13,859 |
| [Full trace, default](binary-capabilities/read-handoff/summary.json) | 4.50 | 6.52 | 1,708 | 36,054 | 3.50 | 5.51 | 2,139 | 13,625 |
| [Two groups, default](binary-capabilities/handoff-split/summary.json) | 2.59 | 51.39 | 1,504 | 41,268 | 2.33 | 44.95 | 1,769 | 16,597 |

For eight clients sharing one stock row, allocation fell from 2.37–2.38× C# in the preceding study to **2.32× on default sockets and 2.33× inline**. On default sockets the SDK had 10.2–21.4% higher p99 and 13.4–15.2% lower throughput than C#. Inline, the corresponding gaps were 17.9–42.3% and 17.1–24.4%. These gaps widened on some schedules. The matched library comparisons above control for run-to-run changes better than comparing C# ratios across studies.

Against the ordinary SDK gate on 47733634, revision handoff reduced p99 by **12.3–27.6%** and increased throughput by **14.2–21.7%** across the four standard runs. Reading the full process trace also retained both gains (−20.1% p99, +22.3% throughput). These five single-group runs had no shared-stock retries. Two independent groups saw 2,304 SDK retries, 1.4% lower p99 and 6.3% more throughput with handoff. The two-group p99 effect changed sign from the preceding study. The [forced stale hint](binary-capabilities/force-conflict/inputs.json) was rejected and the fresh retry committed.

[Replay](../../../../cohesive_evals/order_allocations.py) checks 331,776 native schedule orders, 262,144 matched-worker orders and 393,216 duplicate-worker orders. The 65,536 profiled orders, forced conflict, warmups and allocation counters are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study binary-capabilities
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study binary-capabilities --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/binary-capabilities"
```


## Transition update execution

Reusing pending changes saved **about 385 bytes per order** across 32 paired comparisons. Shared-SKU allocation fell from 2.40–2.41× C# in the preceding study to **2.37–2.38×**. Timing controls showed no consistent regression. The single-group p99 and throughput gains from revision handoff persisted. Two writer groups still showed a p99 penalty.

### Where the two writes allocate

The inventory debit subtracts the quantity from available stock and advances the revision. The order, reservation and outbox transitions initialize new state without issuing updates. We checked each result and revision before measuring 16,384 decisions per transition after 1,024 warmups on .NET 10.0.13, macOS arm64. A [single-threaded driver](transition-updates/updates.patch) applied [allocation counters](transition-updates/updates-sdk.patch) to a disposable copy of the baseline. No instrumentation entered the native timing binaries.

The [raw counters](transition-updates/before-updates/counters.json) recorded 32,768 sets. Across the two writes, expression evaluation cost 761 B including operand reads and typed validation. Retrieving the prior values cost 344 B including the original observation reads. The [breakdown](transition-updates/before-updates/summary.json) subtracts those nested intervals from their parents. Costs below are per order, rounded independently.

| Update work | Bytes |
|---|---:|
| Pending-write dictionary | 336 |
| Expression evaluation outside reads and typed validation | 304 |
| Original reads during expression evaluation | 296 |
| Recording patch trace events | 240 |
| Original reads to establish prior values | 232 |
| Typed result wrapping and validation | 160 |
| Prior value wrapping | 160 |
| Executed patches and their operations | 160 |
| Resolving the target and prior value outside original reads | 112 |
| Change detection and commit list | 88 |
| Total | 2,089 |

The dictionary was the largest individual interval. [SDK e1a339d4](https://github.com/cohesivesystems/cohesive/commit/e1a339d44fd6c8b2b2dec3dfa58f7f7466a48d38) reads up to four changed patches directly from the commit list. A no-op must satisfy later candidate reads without generating another original read, so it triggers indexing even though it stays out of the commit list. Larger lists, overlapping paths and whole-state reconstruction use the index. Ordinary writes, machine assignments and derived fields all record through the same method.

### Uninstrumented results

| Bytes per order | [56ad2baf](transition-updates/before-transition/counters.json) | [e1a339d4](transition-updates/after-transition/counters.json) |
|---|---:|---:|
| Inventory decision | 4,289 | 3,905 |
| All four decisions, including inventory | 8,499 | 8,114 |
| Applying all four projections | 1,840 | 1,840 |
| Creation validation within projection | 192 | 192 |

The inventory decision saved about **384 bytes (9.0%)**. The dictionary explains 336 bytes. In the baseline Release assembly, `ReadCandidate` begins by allocating a compiler-generated closure capturing `FieldPath` for a descendant filter. Calling its constructor directly with `newobj` 16,384 times measured 24 bytes per object using the thread allocation counter. Moving that filter to `ReadIndexedCandidate` removes both captures from the two-set path, accounting for the remaining 48 bytes.

In separate Linux allocation profiles, eight clients shared one SKU. Each implementation ran 16,384 measured orders per SDK revision. Cohesive went from [33,002](transition-updates/before/summary.json) to [32,514 B/order](transition-updates/after/summary.json) and C# from 13,895 to 13,747. EventPipe coverage was 100.4–100.8% of process counters. The nearest `ExecuteUpdate` frame accounted for about 885 → 663 sampled bytes per order. Nested frames are attributed separately, so those estimates cover less work than the direct counters. Binary operator capability lookup now leads the sampled model and transition methods at about 872 bytes per order.

Serialized execution evidence matched for all four transitions across eight deterministic placements ([before](transition-updates/before-storage/summary.json), [after](transition-updates/after-storage/summary.json)). The complete process trace matched for 128 orders ([before](transition-updates/before-trace-reads/summary.json), [after](transition-updates/after-trace-reads/summary.json)). First access allocated 4,472 bytes, repeated access zero.

### Matched workers

The [first wave](transition-updates/warm/summary.json), [repeat](transition-updates/repeat/summary.json), [reversed wave](transition-updates/reversed/summary.json) and [reversed repeat](transition-updates/reversed-repeat/summary.json) used one driver and stock Npgsql. We varied only `Cohesive.Transitions.dll` and the process-wide socket setting. Workers [reported the loaded library hash](validation-buffers/transitions.patch). Each launch rotated four workers through eight warmup batches and 32 measured batches of 128 orders. Reversed waves exchanged the library assignments within each socket setting. [Combined results](transition-updates/combined.json) give each launch equal weight. Batch p99 uses the median of each worker’s batch percentiles. Pooled p99 uses all 4,096 placements per worker per launch.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| Updates only, default | −0.4% | −4.1% | −3.9% | +0.3% | −1.2% |
| Updates only, inline | −1.2% | +0.8% | +2.3% | +3.4% | −1.2% |
| Inline only, e1a339d4 | −16.0% | −13.6% | −14.8% | +23.6% | +2.2% |
| Inline only, 56ad2baf | −17.9% | −18.9% | −11.3% | +18.8% | +2.2% |
| e1a339d4 inline vs 56ad2baf default | −16.1% | −17.7% | −15.4% | +21.9% | +1.0% |

Both socket policies saved about **385 B/order (1.2%)**, with lower allocation in all 32 matched comparisons. Timing depended on worker assignment. With default sockets, pooled p99 moved from −6.3% in the first eight launches to +1.3% after reversal. With inline completions it moved from +11.7% to −5.5%. Across all 16 launches the new library lowered pooled p99 in ten default and seven inline comparisons. Throughput increased in eight default and nine inline comparisons.

On the new SDK, switching from default sockets to inline completions improved throughput in all 16 launches and pooled p99 in 14. This remains a process-wide opt-in setting. Its cost was about 721 additional bytes per order.

### Fixed socket controls

We repeated the comparison with two copies of each build, all four workers on the same socket setting. Each launch contributed one ratio of the new workers’ mean to the old workers’ mean. The table shows medians across launches. Spread is the median larger-to-smaller ratio minus one within each pair of identical builds. The aggregate default row uses 12 launch ratios and 24 same-build pairs.

| Duplicate control | Pooled p99 | P99 spread | Orders/s | Throughput spread | B/order |
|---|---:|---:|---:|---:|---:|
| [Default](transition-updates/replicas-default/summary.json) | −8.9% | 6.9% | −1.2% | 9.3% | −1.2% |
| [Default repeat](transition-updates/default-repeat/summary.json) | −0.8% | 10.4% | +3.2% | 6.9% | −1.2% |
| [Default confirmation](transition-updates/default-confirm/summary.json) | +6.5% | 6.2% | +1.2% | 5.6% | −1.2% |
| All 12 default launches | −0.7% | 7.1% | +0.7% | 7.4% | −1.2% |
| [Inline](transition-updates/replicas/summary.json) | −1.9% | 7.2% | +2.8% | 9.8% | −1.1% |

All 16 control launches saw lower allocation. Median allocation spread between identical workers was 0.03% on default sockets and 0.05% inline. The timing changes were smaller than typical same-build variation in both aggregate comparisons. These runs show no repeatable p99 or throughput penalty from the update change. They cannot rule out small effects.

### Native results against C#

Each schedule checked 55,296 orders across one client, independent stock and shared stock, both implementations and both gate policies. The table shows medians with revision handoff enabled. Percentages below use the median of within-round ratios. In the reversed default run, for example, the two throughput medians suggest an SDK lead, but the paired ratios put the SDK 9.6% behind.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](transition-updates/handoff/summary.json) | 5.58 | 9.45 | 1,322 | 32,276 | 5.24 | 9.51 | 1,362 | 13,614 |
| [Default, reversed](transition-updates/handoff-repeat/summary.json) | 7.21 | 13.21 | 1,057 | 32,260 | 7.52 | 10.80 | 994 | 13,614 |
| [Inline](transition-updates/inline-handoff/summary.json) | 5.55 | 9.96 | 1,362 | 32,988 | 4.17 | 7.69 | 1,694 | 13,859 |
| [Inline, reversed](transition-updates/inline-handoff-repeat/summary.json) | 4.29 | 6.11 | 1,782 | 33,011 | 3.17 | 5.15 | 2,399 | 13,859 |
| [Full trace, default](transition-updates/read-handoff/summary.json) | 5.02 | 6.94 | 1,526 | 36,742 | 4.37 | 6.20 | 1,757 | 13,619 |
| [Two groups, default](transition-updates/handoff-split/summary.json) | 3.38 | 67.99 | 1,130 | 42,230 | 2.74 | 52.87 | 1,465 | 16,590 |

Against hand-written C# with the same socket policy, allocation was **2.37× on default sockets and 2.38× inline**. Across the two default schedules p99 was 8.7–14.1% higher and throughput 5.2–9.6% lower. With both clients inline, p99 was 18.7–25.3% higher and throughput 21.2–23.1% lower.

Compared with the ordinary SDK gate on this same revision, handoff reduced shared-SKU p99 by **12.1–22.0%** and increased throughput by **18.1–24.9%** in those four schedules. Reading the full trace on default sockets also retained both gains (−14.3% p99 and +15.6% throughput). None of those five schedules needed a retry for shared stock.

With two independent writer groups, handoff incurred 2,304 SDK retries. Throughput rose 2.7% but p99 worsened 7.1% relative to the ordinary gate. The single-group latency benefit did not carry over to this contention pattern. The [forced stale hint](transition-updates/force-conflict/inputs.json) was rejected and the fresh retry committed.

[Replay](../../../../cohesive_evals/order_allocations.py) checks 331,776 native schedule orders, 262,144 matched-worker orders and 262,144 duplicate-worker orders. The 65,536 profiled orders, forced conflict, warmups and allocation counters are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study transition-updates
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study transition-updates --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/transition-updates"
```


## CLR property conversion

**Shallow CLR projection saved 528 bytes per set of order inputs.** The SDK allocated 1.6% less per placement in both socket configurations. Revision handoff retained its p99 and throughput advantages. A timing concern remains for default workers interleaved with inline workers. It did not reproduce consistently with all workers on the default setting.

### Cycle detection and field storage

The [baseline EventPipe profile](clr-properties/before/summary.json) attributed about **1,126 bytes per shared-stock order** to `ObservationValue.FromClrObjectProperties`, the largest sampled model or transition method. A conversion keeps its result fields and discards the set of references used during traversal. We measured these separately in a disposable [SDK export](clr-properties/traffic-sdk.patch) with the [same projection driver](clr-properties/traffic.patch) as the field study. Counters surround cycle tracking, array allocation, getter calls and wrapping the completed array. They exclude nested conversions from the outer receiver’s measurement.

The driver creates inputs outside the counters, checks independent expected JSON, warms each shape 1,024 times and then measures 16,384 conversions on .NET 10.0.13, macOS arm64. The stock hit visits both the result wrapper and its entity. The three top-level calls each start a new traversal.

| [Baseline bytes per input](clr-properties/before-traffic/counters.json) | Cycle tracking | Field arrays | Field wrappers | Getter boxing | [Before](clr-properties/before-projection/summary.json) | [After](clr-properties/after-projection/summary.json) |
|---|---:|---:|---:|---:|---:|---:|
| Request | 176 | 184 | 32 | 48 | 440 | 264 |
| Stock hit | 176 | 248 | 64 | 48 | 536 | 360 |
| Order miss | 176 | 64 | 32 | 0 | 272 | 96 |
| Total | 528 | 496 | 128 | 96 | 1,248 | 720 |

**Cycle tracking was the largest individual cost and accounted for 42.3% of conversion bytes.** The retained arrays and wrappers together cost 624 bytes. The last two columns come from unmodified SDKs. The instrumented [breakdown](clr-properties/before-traffic/summary.json) has another 0.38 bytes per set outside these intervals. Values in the table are rounded.

[SDK 56ad2baf](https://github.com/cohesivesystems/cohesive/commit/56ad2bafaa617e9ca151976c89cb42c77c30d708) keeps two active reference ancestors in a local value and allocates an identity set only for deeper paths. Objects, dictionaries and sequences share the traversal. Each exit removes the current ancestor, so sibling branches can reference the same instance. This keeps cycle checks active, leaves value receivers out of the path and retains no caller objects across conversions. The result representation, getter order and alias rules are unchanged.

Across four Linux allocation captures of 16,384 orders each, the SDK measured **33,164 → 32,836 B/order** and C# measured 13,630 → 13,672. EventPipe coverage was 100.5–100.8% of process counters. The [new profile](clr-properties/after/summary.json) sampled about 657 B/order in CLR property conversion and 1,041 in transition update execution. Allocation samples, isolated counters and end-to-end process totals have different scopes. The matched workers below isolate the library change.

The [before](clr-properties/before-transition/summary.json) and [after](clr-properties/after-transition/summary.json) transition measurements were unchanged. Serialized evidence matched for all four transitions across eight deterministic placements ([before](clr-properties/before-storage/summary.json), [after](clr-properties/after-storage/summary.json)) and complete processes across 128 orders ([before](clr-properties/before-trace-reads/summary.json), [after](clr-properties/after-trace-reads/summary.json)). Reading evidence cost 4,472 bytes on first access and zero on repeat.

### Matched workers

The [first wave](clr-properties/warm/summary.json) and [repeat](clr-properties/repeat/summary.json) exchanged only `Cohesive.dll` on the same worker executable with stock Npgsql. Workers [reported the loaded assembly hash](state-fields/model.patch) and the process-wide socket setting. Every launch rotated four workers through a balanced batch schedule with eight warmups and 32 measured batches of 128 orders per worker. The original eight launches showed worse default pooled p99 in seven and lower default throughput in all eight. We kept those results and added a [reversed wave](clr-properties/reversed/summary.json) and [repeat](clr-properties/reversed-repeat/summary.json). These exchanged library positions within each socket pair, retaining the same batch order. The second set ran later, so schedule and host conditions can both influence the difference. [Combined ratios](clr-properties/combined.json) give equal weight to all 16 launches. Batch p99 uses the median of the worker’s 32 batch percentiles. Pooled p99 covers all 4,096 orders in that worker’s launch.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| Projection only, default | +0.2% | +0.6% | +9.4% | −2.4% | −1.6% |
| Projection only, inline | +0.9% | −0.4% | −0.5% | −0.8% | −1.6% |
| Inline only, 56ad2baf | −11.9% | −11.8% | −25.0% | +20.2% | +2.3% |
| Inline only, 3c6ff8f8 | −13.1% | −14.6% | −17.8% | +17.0% | +2.2% |
| 56ad2baf inline vs 3c6ff8f8 default | −11.8% | −10.5% | −14.2% | +16.2% | +0.6% |

The library saved a median **531 B/order with default sockets and 528 inline**, winning all 32 allocation comparisons. On default sockets the original eight launches had +14.0% pooled p99 and −2.5% throughput. Reversing the roles gave +7.3% and −2.4%. Across all 16, pooled p99 worsened in 13 and throughput in 14. Median batch p99 shifted by only +0.6%. For the inline workers, pooled p99 improved in eight launches and worsened in eight.

Turning on inline completions on the new SDK improved pooled p99 and throughput in all 16 launches. This setting applies to the entire process and remains opt-in.

### Fixed socket controls

We ran two workers per revision with all four using the same socket policy. The first default control went in the opposite direction from the mixed schedule, so we repeated that control twice. For each launch we divided the mean of the two new workers by the mean of the two old workers. The table reports medians of those ratios. Spread is the median larger-to-smaller ratio minus one within each same-build pair. The aggregate row uses all 12 default launch ratios and 24 same-build pairs.

| Duplicate control | Pooled p99 | P99 spread | Orders/s | Throughput spread | B/order |
|---|---:|---:|---:|---:|---:|
| [Default](clr-properties/replicas-default/summary.json) | −12.8% | 5.4% | +0.7% | 3.1% | −1.6% |
| [Default repeat](clr-properties/default-repeat/summary.json) | +6.5% | 12.2% | −2.3% | 4.1% | −1.6% |
| [Default confirmation](clr-properties/default-confirm/summary.json) | +0.0% | 5.9% | +1.8% | 2.9% | −1.6% |
| All 12 default launches | −2.0% | 9.4% | +0.7% | 3.4% | −1.6% |
| [Inline](clr-properties/replicas/summary.json) | −4.2% | 15.8% | +2.6% | 4.3% | −1.6% |

The new library used fewer bytes in every duplicate launch. In the 12 default-only launches, pooled p99 improved six times and worsened six times. Throughput split six and six as well. Both aggregate changes were smaller than same-build spread. This supports the allocation saving and leaves the default timing signal in the mixed runs unresolved. The separate controls cannot demonstrate equivalence or establish whether scheduling itself caused that signal.

### Native results against C#

Each schedule checked 55,296 orders across one client, independent stock and shared stock, both implementations and both gate policies. These are shared-stock medians with handoff enabled. Percentage comparisons use the median of within-round ratios, so dividing the displayed medians can give a different result. For example, the first default schedule’s SDK p99 median is lower than C#’s, but its paired p99 ratio is 7.5% higher. Both clients ran more than twice as fast on the reversed default schedule.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](clr-properties/handoff/summary.json) | 9.92 | 16.10 | 741 | 32,634 | 9.32 | 16.81 | 789 | 13,618 |
| [Default, reversed](clr-properties/handoff-repeat/summary.json) | 4.84 | 6.56 | 1,575 | 32,668 | 4.23 | 5.71 | 1,818 | 13,616 |
| [Inline](clr-properties/inline-handoff/summary.json) | 4.33 | 5.66 | 1,788 | 33,395 | 2.92 | 4.89 | 2,521 | 13,859 |
| [Inline, reversed](clr-properties/inline-handoff-repeat/summary.json) | 4.36 | 5.73 | 1,776 | 33,394 | 2.93 | 5.00 | 2,505 | 13,859 |
| [Full trace, default](clr-properties/read-handoff/summary.json) | 5.50 | 10.01 | 1,284 | 37,133 | 4.49 | 7.60 | 1,612 | 13,624 |
| [Two groups, default](clr-properties/handoff-split/summary.json) | 5.95 | 118.26 | 634 | 42,556 | 5.12 | 102.53 | 753 | 16,558 |

Across both launch orders, the SDK used **2.40× C# bytes on default scheduling and 2.41× inline**. Default p99 was 7.5–15.7% higher and throughput 10.1–14.8% lower than C#. With both clients inline, p99 was 15.4–16.5% higher and throughput 28.4–29.5% lower.

In those four runs, revision handoff reduced p99 by 18.4–21.4% and increased throughput by 16.9–19.8% against the ordinary SDK gate. The single-group runs needed no retries. Two writer groups exercised 2,322 SDK retries. The [forced stale hint](clr-properties/force-conflict/inputs.json) was rejected and the fresh retry committed.

[Replay](../../../../cohesive_evals/order_allocations.py) checks 331,776 native schedule orders, 262,144 matched-worker orders and 262,144 duplicate-worker orders. The 65,536 profiled orders, forced conflict, warmups and allocation counters are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study clr-properties
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study clr-properties --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/clr-properties"
```

## Immutable state validation

**Validating immutable snapshots directly cut allocation by 6.1–6.2% across both socket settings.** With eight clients sharing one SKU, Cohesive allocated 2.43–2.45× as much as hand-written C#, down from 2.60–2.61×. Revision handoff retained its p99 and throughput gains. The library swap alone had inconsistent effects on pooled p99.

### Where the bytes went

The [baseline Linux profile](validation-buffers/before/summary.json) attributed about 1,334 bytes per shared-stock order to constructing `MutableStateBuffer`, the largest individual allocation site among model and transition methods. To separate its costs, a [single-threaded probe](validation-buffers/arrays.patch) measured current-thread allocations around [each array construction](validation-buffers/arrays-sdk.patch) in a disposable copy of SDK `ce7652e2`. It checked each transition’s result, warmed up 1,024 times and projected 16,384 times on macOS arm64 with .NET 10.0.13. The native timing binaries contain no counters.

| [Bytes per order](validation-buffers/before-arrays/counters.json) | Original values | Pending values | Two presence arrays | Total |
|---|---:|---:|---:|---:|
| Inventory update | 0 | 0 | 0 | 0 |
| Order | 184 | 184 | 64 | 432 |
| Reservation | 152 | 152 | 64 | 368 |
| Outbox | 184 | 184 | 64 | 432 |
| Total | 520 | 520 | 192 | 1,232 |

The two value arrays accounted for **84.4%** of the array bytes. All 49,152 calls to this constructor came from the three creates and none wrote a field. The inventory update uses a different projection path. [SDK 3c6ff8f8](https://github.com/cohesivesystems/cohesive/commit/3c6ff8f80da861c04a361b11b3dee7465599c67b) reads the immutable fields directly and reuses the interpreter for each entity definition. Computed fields still get a private working copy so later expressions see earlier results in declaration order. The receiving definition checks the observation once, then checks computed values, constraints, invariants and machine classification.

The uninstrumented [before](validation-buffers/before-transition/counters.json) and [after](validation-buffers/after-transition/counters.json) controls measured **2,480 → 192 B** for the three creation validations and **4,128 → 1,840 B** for all four projections. These measurements overlap. Of the 2,288 bytes saved, 1,232 came from the arrays. The rest includes the buffer and interpreter objects and a redundant state wrapper and validation pass. Inventory projection stayed at 976 bytes. The four transition decisions, typed snapshots and state construction measured the same on both revisions.

In separate Linux allocation captures with eight clients sharing a stock row, Cohesive went from **35,464 to 33,313 B/order** and C# from 13,640 to 13,774. Each of the four workers ran 16,384 measured orders. EventPipe sampling covered 100.4–100.8% of process allocation counters. The [new profile](validation-buffers/after/summary.json) attributes about 1,184 B/order to converting CLR object properties, now the largest sampled model or transition site. These estimates overlap the direct counters.

Serialized transition evidence matched across eight deterministic placements ([before](validation-buffers/before-storage/summary.json), [after](validation-buffers/after-storage/summary.json)). Complete process evidence also matched for 128 orders ([before](validation-buffers/before-trace-reads/summary.json), [after](validation-buffers/after-trace-reads/summary.json)). First access cost 4,472 bytes and subsequent access allocated zero.

### Matched workers

The [first wave](validation-buffers/warm/summary.json) and [repeat](validation-buffers/repeat/summary.json) varied only `Cohesive.Transitions.dll` and the process-wide socket setting. The driver [verified the loaded library](validation-buffers/transitions.patch). Four workers rotated startup order, with eight warmup batches followed by 32 measured batches of 128 orders each. [Combined results](validation-buffers/combined.json) give equal weight to each of eight launch ratios. Pooled p99 uses all 4,096 measured orders per worker in one launch.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| Validation only, default | −1.8% | −3.1% | −19.3% | +2.6% | −6.2% |
| Validation only, inline | −3.2% | −1.8% | +16.4% | +1.2% | −6.1% |
| Inline only, 3c6ff8f8 | −14.2% | −14.4% | −5.4% | +20.2% | +2.2% |
| Inline only, ce7652e2 | −15.4% | −16.0% | −22.4% | +23.4% | +2.1% |
| 3c6ff8f8 inline vs ce7652e2 default | −18.2% | −18.1% | −12.1% | +24.4% | −4.1% |

The new library allocated less in **all 16 matched pairs**. Pooled p99 on default scheduling improved in five of eight launches (−2.5% and −32.4% by wave). Inline pooled p99 improved in three of eight (+21.7% and +4.8% by wave). Batch p99 uses each worker’s median across batches, while pooled p99 can reflect a few long stalls. For example, [launch two](validation-buffers/warm/summary.json) had pooled p99 of 80.25 → 46.49 ms on default and 34.55 → 69.78 ms inline. All launches count.

On the new SDK, opting into inline socket completions raised throughput in seven of eight launches. Pooled p99 improved in four, with the direction changing between waves. The SDK leaves this process-wide choice to the application.

We also held scheduling fixed and ran two copies of each revision together for four launches each on [default](validation-buffers/replicas-default/summary.json) and [inline](validation-buffers/replicas/summary.json). Change compares the two candidate workers’ mean with the two baseline workers’ mean per launch, then takes the median. Spread is the median larger-to-smaller ratio minus one across eight same-build pairs.

| Metric | Default change | Default spread | Inline change | Inline spread |
|---|---:|---:|---:|---:|
| Pooled p99 | +6.2% | 36.1% | −1.7% | 5.7% |
| Throughput | +2.4% | 9.9% | +0.8% | 2.0% |
| Batch p50 | −3.2% | 5.2% | +0.3% | 1.8% |
| Batch p99 | −4.3% | 8.6% | +1.2% | 4.6% |
| Bytes/order | −6.2% | 0.05% | −6.1% | 0.02% |

Both controls reproduced the allocation saving. Each had two launches with better pooled p99 and two with worse. Both median p99 changes reversed direction relative to the mixed waves and were smaller than the variation between identical workers. Throughput changes were positive but also smaller than same-build variation. These runs do not establish latency equivalence or a repeatable p99 regression from the validation change.

### Native results against C#

Each schedule checked 55,296 placements across one client, independent stock and shared stock, both implementations and both gate policies. This table shows shared-stock medians with revision handoff enabled. Percentage comparisons use the median within-round ratio, which can differ from dividing the displayed medians.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](validation-buffers/handoff/summary.json) | 5.57 | 9.81 | 1,272 | 33,187 | 4.85 | 7.36 | 1,538 | 13,627 |
| [Default, reversed](validation-buffers/handoff-repeat/summary.json) | 6.37 | 11.62 | 1,149 | 33,192 | 5.50 | 10.67 | 1,294 | 13,624 |
| [Inline](validation-buffers/inline-handoff/summary.json) | 5.42 | 9.34 | 1,360 | 33,892 | 4.53 | 7.59 | 1,702 | 13,855 |
| [Inline, reversed](validation-buffers/inline-handoff-repeat/summary.json) | 5.14 | 8.14 | 1,470 | 33,894 | 3.56 | 6.04 | 2,080 | 13,859 |
| [Full trace, default](validation-buffers/read-handoff/summary.json) | 9.12 | 13.77 | 854 | 37,648 | 9.26 | 14.07 | 835 | 13,613 |
| [Two groups, default](validation-buffers/handoff-split/summary.json) | 3.18 | 64.03 | 1,143 | 43,390 | 2.79 | 55.32 | 1,328 | 16,587 |

The four single-group runs with normal evidence access used **2.43–2.45× C# bytes**. With default scheduling, p99 was 9.3–24.9% higher and throughput 14.0–16.7% lower than C#. With inline completions in both clients, p99 was 23.4–36.7% higher and throughput 26.0–26.6% lower. Compared with Cohesive’s ordinary gate in the same rounds, revision handoff cut p99 by 7.3–14.4% and increased throughput by 14.2–19.1% with zero retries. Two independent groups exercised 2,304 SDK retries. The [forced conflict](validation-buffers/force-conflict/inputs.json) rejected a stale revision and committed the fresh retry.

[Replay](../../../../cohesive_evals/order_allocations.py) checks 331,776 native schedule orders, 131,072 matched-worker orders and 131,072 duplicate-worker orders. The 65,536 profiled orders, forced conflict, warmups and allocation controls are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study validation-buffers
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study validation-buffers --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/validation-buffers"
```

## Transition state and observation fields

**Compact observation fields lowered shared-stock allocation from 2.72–2.73× to 2.60–2.61× hand-written C#.** The native runs used eight clients sharing one stock row. Full process and transition evidence matched byte for byte.

### Allocation sources

Eight clients shared one PostgreSQL stock row, one gate and revision handoff. Each fresh Linux worker ran two warmups of 128 orders and then 16,384 profiled placements. Each capture checked one initial inventory read, 16,383 revision hints, zero retries, the order readbacks and final database state. In these four runs, sampled traffic covered 100.4–100.8% of measured allocations. They are separate from the timing runs.

| Bytes per shared-stock order | [6ec823d2](state-fields/before/summary.json) | [ce7652e2](state-fields/after/summary.json) |
|---|---:|---:|
| Cohesive, process counter | 37,408 | 35,555 |
| C#, process counter | 13,647 | 13,591 |
| Excess | 23,761 | 21,964 |
| CLR property projection, sampled excess | 1,783 | 1,119 |
| Mutable state buffer constructor, sampled excess | 1,340 | 1,366 |

Converting CLR objects was the largest individual allocation site among model and transition methods. Small typed inputs, read results and object expressions all constructed immutable sorted dictionaries. EventPipe sampled about 1,704 B/order in string-to-observation tree nodes and 1,178 in field enumerators on the original SDK. The new profile found no such node samples and about 299 B/order in field enumerators. Compact key/value arrays accounted for about 1,386 B/order and their wrappers for 221. A tick is attributed to one recognized frame. Method and type views overlap, and a missing sample does not prove zero allocations.

[SDK ce7652e2](https://github.com/cohesivesystems/cohesive/commit/ce7652e2ee4d796e8664e3a274268083aa67fd05) reuses the existing immutable field vector for up to 16 properties. CLR getters run in the same order and the last JSON alias still wins. Expression keys remain ordinal and unique, with duplicates rejected before evaluating the duplicate's value. Both paths publish sorted fields. Larger objects retain the tree implementation.

### Direct allocation controls

The [projection probe](state-fields/Projection.cs.in) checked the three input shapes against independent JSON and measured 16,384 conversions each on .NET 10.0.13, macOS arm64. We constructed the typed inputs before measuring. [Before](state-fields/before-projection/summary.json) and [after](state-fields/after-projection/summary.json), the request cost 704 → 440 bytes, the stock hit 944 → 536 and the order miss 416 → 272. Together they saved 816 bytes per set of inputs.

The [transition probe](Costs.cs.in) measured the four decisions and their projections independently. Each control first checked its applied outcome, state and revision. Values below are bytes per operation, rounded from the [original](state-fields/before-transition/counters.json) and [candidate](state-fields/after-transition/counters.json) counters.

| Operation | Decision before | Decision after | Projection before | Projection after |
|---|---:|---:|---:|---:|
| Inventory debit | 4,289 | 4,289 | 976 | 976 |
| Order creation | 1,720 | 1,416 | 1,192 | 1,072 |
| Reservation creation | 1,641 | 1,376 | 1,128 | 1,008 |
| Outbox creation | 1,721 | 1,416 | 1,192 | 1,072 |
| Four transitions | 9,371 | 8,499 | 4,488 | 4,128 |

Construction from existing fields fell from 1,136 to 992 bytes and creation validation from 2,696 to 2,480. Those controls overlap projection. Typed snapshot construction held at 1,248 bytes. The isolated counters explain where costs changed. They use a different runtime environment and should not be added to the Linux totals.

Full serialized [transition evidence](state-fields/after-storage/summary.json) matched the [baseline](state-fields/before-storage/summary.json) over eight independent placements. The complete process evidence SHA-256 also matched across 128 reads per SDK ([before](state-fields/before-trace-reads/summary.json), [after](state-fields/after-trace-reads/summary.json)). First access still allocated 4,472 bytes and repeated access allocated zero.

### Library comparison and duplicate control

The [first wave](state-fields/warm/summary.json) and [repeat](state-fields/repeat/summary.json) used the same executable, original dependencies and stock Npgsql. Only `Cohesive.dll` and the process-wide socket setting varied. Each worker reported the [loaded assembly digest](state-fields/model.patch) and socket setting. Four workers rotated through each startup position on fresh databases. Eight warmup batches preceded 32 measured batches of 128 orders per worker. Batch order balanced position and immediate predecessor. [Combined ratios](state-fields/combined.json) give equal weight to each of the eight launches, pooling 4,096 orders per worker within a launch for p99.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| Fields only, default | +1.3% | +2.2% | +13.6% | −1.4% | −4.5% |
| Fields only, inline | −0.6% | −0.6% | +3.4% | −2.9% | −4.4% |
| Inline only, ce7652e2 | −23.6% | −19.2% | −16.3% | +24.2% | +2.0% |
| Inline only, 6ec823d2 | −24.6% | −17.0% | −6.6% | +23.3% | +1.9% |
| ce7652e2 inline vs 6ec823d2 default | −25.6% | −19.4% | −2.4% | +18.6% | −2.6% |

The new library used fewer bytes in all 16 matched comparisons. With inline completions, the first wave showed higher pooled p99 and lower throughput, while the second wave reversed both. Default scheduling showed pooled p99 increases in both waves (+8.2% and +20.6%). We retained all launches. On the new SDK, enabling inline completions cut pooled p99 by 16.3% and increased throughput by 24.2%, winning six and eight launches respectively. The SDK leaves the process-wide switch unchanged.

The [inline control](state-fields/replicas/summary.json) ran two copies of each build across four more rotations. With default scheduling, pooled p99 increased in seven of the first eight comparisons. We added a separate [default control](state-fields/replicas-default/summary.json) with the same duplicate-worker design to test that signal. Each launch compared the mean of the two candidate metrics with the mean of the two original metrics. Spread is the median of the larger metric divided by the smaller minus one across eight same-build pairs.

| Metric | Default change | Default spread | Inline change | Inline spread |
|---|---:|---:|---:|---:|
| Pooled p99 | +0.6% | 4.8% | −4.4% | 14.8% |
| Throughput | −0.5% | 3.8% | +3.5% | 7.0% |
| Batch p50 | +2.0% | 5.3% | −6.8% | 4.3% |
| Batch p99 | +0.8% | 7.6% | −0.8% | 9.1% |
| Bytes/order | −4.5% | 0.01% | −4.4% | 0.03% |

The large default p99 increase did not repeat in the default-only control. Pooled p99 and throughput each improved in two launches and worsened in two. In both socket controls the median changes for p99 and throughput were smaller than same-build spread. This supports the allocation saving and continued handoff and inline gains, while leaving some uncertainty about default p99 on a busy host. Same-build spread alone cannot establish equivalence.

### Native results against C#

Each schedule contains 55,296 checked placements across single-client, independent-stock and shared-stock cases, both clients and both gate policies. The table shows shared-stock medians with handoff enabled. Percentage differences use median within-round ratios. Host load changed between runs, so absolute times from different launches do not isolate a code change.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](state-fields/handoff/summary.json) | 19.41 | 35.06 | 386 | 35,227 | 16.11 | 29.82 | 448 | 13,563 |
| [Default, reversed](state-fields/handoff-repeat/summary.json) | 5.57 | 7.78 | 1,376 | 35,378 | 4.51 | 7.02 | 1,564 | 13,607 |
| [Inline](state-fields/inline-handoff/summary.json) | 4.88 | 7.06 | 1,550 | 36,114 | 3.55 | 5.99 | 1,985 | 13,859 |
| [Inline, reversed](state-fields/inline-handoff-repeat/summary.json) | 5.05 | 8.52 | 1,440 | 36,107 | 4.01 | 6.83 | 1,755 | 13,858 |
| [Full trace, default](state-fields/read-handoff/summary.json) | 5.64 | 10.80 | 1,292 | 39,859 | 4.54 | 9.48 | 1,630 | 13,620 |
| [Two groups, default](state-fields/handoff-split/summary.json) | 6.80 | 133.48 | 564 | 45,524 | 6.24 | 123.29 | 616 | 16,563 |

Across both launch orders with one shared gate and normal evidence access, the SDK allocated 2.60–2.61× C#. Default p99 was 15.6–24.4% higher and throughput was 12.8–14.1% lower than C#. With both clients inline, p99 was 15.9–30.7% higher and throughput was 22.2–23.4% lower. Absolute default throughput changed more than threefold between launch orders for both clients. Against the ordinary SDK gate, revision handoff reduced p99 by 8.3–19.3% and improved throughput by 14.8–19.1% with no retries in those four runs. Two independent writer groups exercised 2,367 SDK retries. The forced stale revision was rejected and the fresh retry committed.

[Replay](../../../../cohesive_evals/order_allocations.py) covers 331,776 native schedule orders, 131,072 four-worker orders and 131,072 duplicate-worker orders. The 65,536 profiled orders, forced stale-hint recovery, warmups and allocation counters are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study state-fields
python3.13 -B -m cohesive_evals.order_allocations "$probe" --study state-fields --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/state-fields"
```

## Shared-stock process allocations

**The process reducer saved about 3.7 KB per shared-stock order.** With eight clients, the integrated SDK now allocates 2.72–2.73× as much as hand-written C#, down from about 3×. Full process and transition evidence matched byte for byte.

### Allocation profile

Eight clients shared one stock row, one admission gate and revision handoff. Each fresh process checked behavior, warmed up twice with 128 orders and then marked 16,384 orders for EventPipe. All four captures made one stock read, accepted 16,383 hints and had zero retries. We counted process allocations between the markers and sampled allocation sites independently. Coverage ranged from 100.4% to 100.8%. These diagnostic timings are excluded from latency comparisons.

| Bytes per order | [e076acd3](allocations/before/summary.json) | [9a7cd9b0](allocations/after/summary.json) |
|---|---:|---:|
| SDK counter | 40,917 | 37,286 |
| Hand-written Npgsql counter | 13,837 | 13,695 |
| Excess | 27,079 | 23,591 |
| SDK / C# | 2.96× | 2.72× |
| Process execution, sampled excess | 14,431 | 10,228 |
| Transitions, sampled excess | 9,499 | 10,045 |
| Model, sampled excess | 4,066 | 4,502 |
| Npgsql, sampled excess | −7,234 | −7,196 |

Each sample belongs to its nearest recognized frame. Subtracting C# by namespace retains negative contributions where C# allocates more. Inlining can move attribution. A second grouping by exact object type found `PortableValue` first at about 2,453 B/order on the baseline. These two views overlap. Sampling weights estimate traffic and are too coarse to infer the exact cost of individual objects.

[SDK 9a7cd9b0](https://github.com/cohesivesystems/cohesive/commit/9a7cd9b0fe85bf15a86c89defbda82d6dd84ac12) skips intermediate active-token copies for sequential nodes that advance or finish before the scheduler resumes. It also avoids empty cleanup scans, reuses immutable direct bindings with matching contracts after evaluation and pools the private asynchronous observer state machines. Contract validation, coordination, fault handling and the published evidence stay in place.

- Direct constructor counters on macOS arm64 found [22](allocations/before-storage/summary.json) → [11](allocations/after-storage/summary.json) token copies plus one original. At 80 bytes each this saved 880 B/order.
- [28](allocations/before-values/summary.json) → [24](allocations/after-values/summary.json) portable values at 80 bytes each saved another 320 B/order. The SDK still converts subjects and other bindings that need a different contract.
- Sampled state machine traffic for the two private observer methods fell from about 976 to 26 B/order. These figures describe the combined change. Only the constructor counters give exact object savings.
- Eight deterministic placements per build retained the same SHA-256 over the four serialized transition evidence records. Across 128 [before](allocations/before-trace-reads/summary.json) and [after](allocations/after-trace-reads/summary.json) process evidence reads, serialized bytes matched, with all six operations. First access allocated 4,472 bytes and repeated access allocated zero.

### Paired process library comparison

[First wave](allocations/warm/summary.json) and [repeat](allocations/repeat/summary.json) each rotate four warm workers through four launch positions on fresh databases. All workers share the same executable, baseline dependencies and stock Npgsql. Only `Cohesive.Processes.dll` and the process-wide socket setting vary. Workers report their assembly digest and setting. After eight warmup batches per worker, 32 batches of 128 orders balance position and predecessor. Pooled p99 uses 4,096 orders per worker per launch. [Combined effects](allocations/combined.json) are medians of all eight within-launch ratios.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| Reducer only, default | +1.1% | −1.1% | +1.9% | −0.4% | −9.2% |
| Reducer only, inline | +2.8% | +2.0% | +3.6% | −2.7% | −8.8% |
| Inline only, 9a7cd9b0 | −13.5% | −9.7% | −13.0% | +15.2% | +1.8% |
| Inline only, e076acd3 | −17.3% | −12.8% | −14.7% | +20.3% | +1.4% |
| 9a7cd9b0 inline vs e076acd3 default | −11.7% | −10.9% | −12.2% | +16.1% | −7.5% |

Changing only the process library saved 9.2% with default scheduling and 8.8% inline. All 16 comparisons used fewer bytes. With the new library, switching from default to inline cut pooled p99 by 13.0% and raised throughput by 15.2%, winning all eight launches on both metrics. The SDK leaves that process-wide option off by default.

With scheduling fixed, pooled p99 rose 1.9% under default scheduling and 3.6% inline. Inline throughput fell 2.7% in each wave. The old default worker’s pooled p99 ranged from 6.6 to 101 ms across launches. We kept all launches, including periods when other Docker workloads were active.

### Inline control with duplicate workers

The [fixed-inline control](allocations/replicas/summary.json) repeated four rotations on fresh databases with two independent copies of each build, all running inline. For each launch we compared the mean of the two new worker metrics against the mean of the two old ones. We report the median ratio across launches. The same-build spread is the median of the larger divided by the smaller metric minus one across eight duplicate pairs.

| Metric | New versus old | Same-build spread |
|---|---:|---:|
| Pooled p99 | −5.1% | 11.3% |
| Throughput | +2.8% | 3.0% |
| Batch p50 | +1.6% | 4.5% |
| Batch p99 | +1.9% | 6.9% |
| Bytes/order | −8.9% | 0.08% |

Throughput increased and allocation fell in all four launches. Pooled p99 improved twice and worsened twice. The apparent inline latency and throughput penalties in the four-way comparison did not repeat consistently. The allocation reduction is clear. These results cannot rule out small latency changes.

### Native outcome checks

The initial six schedules used the exact isolated SDK. Host load varied substantially between runs. The reversed default control was about twice as fast for both clients, so cross-run timings cannot isolate this optimization.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](allocations/handoff/summary.json) | 10.06 | 16.45 | 749 | 37,042 | 8.03 | 12.48 | 942 | 13,620 |
| [Default, reversed](allocations/handoff-repeat/summary.json) | 5.01 | 7.24 | 1,503 | 37,062 | 4.27 | 6.10 | 1,764 | 13,613 |
| [Inline](allocations/inline-handoff/summary.json) | 4.28 | 5.76 | 1,796 | 37,787 | 2.91 | 4.86 | 2,549 | 13,859 |
| [Inline, reversed](allocations/inline-handoff-repeat/summary.json) | 4.30 | 5.85 | 1,799 | 37,790 | 2.93 | 4.94 | 2,513 | 13,859 |
| [Full trace, default](allocations/read-handoff/summary.json) | 9.04 | 15.74 | 856 | 41,508 | 6.91 | 12.24 | 1,030 | 13,617 |
| [Two groups, default](allocations/handoff-split/summary.json) | 8.15 | 164.66 | 433 | 47,490 | 6.29 | 128.69 | 577 | 16,553 |

[SDK 6ec823d2](https://github.com/cohesivesystems/cohesive/commit/6ec823d2a960ce13d67016d62769b51cb3ad6488) integrates main at 502f4346. Query reads enter the guarded session before authorization and pass its transaction to the reader. We reran all six schedules on that tip. Each row shows separate medians. Relative comparisons use paired within-round ratios.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](allocations/integrated/handoff/summary.json) | 8.74 | 13.56 | 885 | 37,036 | 7.33 | 11.94 | 974 | 13,625 |
| [Default, reversed](allocations/integrated/handoff-repeat/summary.json) | 5.00 | 7.35 | 1,468 | 37,052 | 4.30 | 5.83 | 1,769 | 13,617 |
| [Inline](allocations/integrated/inline-handoff/summary.json) | 4.72 | 7.42 | 1,597 | 37,777 | 3.82 | 6.69 | 1,934 | 13,858 |
| [Inline, reversed](allocations/integrated/inline-handoff-repeat/summary.json) | 9.36 | 14.03 | 833 | 37,715 | 6.78 | 12.34 | 1,099 | 13,842 |
| [Full trace, default](allocations/integrated/read-handoff/summary.json) | 12.85 | 19.30 | 590 | 41,508 | 11.81 | 17.23 | 618 | 13,616 |
| [Two groups, default](allocations/integrated/handoff-split/summary.json) | 5.15 | 100.91 | 810 | 47,508 | 4.26 | 84.19 | 870 | 16,575 |

Across four single-gate runs with normal evidence access, paired p99 was 18.8–22.6% higher than C# and throughput was 13.4–19.8% lower. Against the ordinary SDK gate, revision handoff cut p99 by 9.3–14.6% and increased throughput by 12.0–18.6% with zero retries. Two independent gates recorded 2,384 retries, with p99 up 0.1% and throughput up 9.0% against ordinary gates. Both SDK pins passed forced stale-hint recovery and final row checks.

[Replay](../../../../cohesive_evals/order_allocations.py) verifies 860,160 timed orders across the two six-schedule matrices (663,552), the two four-worker waves (131,072) and the fixed-inline control (65,536). The 65,536 profiled orders, constructor checks, forced conflicts and warmups are separate. See [measurement and replay](#measurement-and-replay) for setup.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_allocations "$probe"
python3.13 -B -m cohesive_evals.order_allocations "$probe" --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/allocations"
```

## Socket submission and completion scheduling

**The largest measured interval was waiting for the PostgreSQL reply. The strongest improvement came from letting the dedicated Linux worker run socket completions inline.** In the longer comparison, the new adapter with inline completions reduced pooled p99 by 17.3%, increased throughput by 22.6% and saved 1.3% of allocations against the previous adapter with default scheduling. Both clients benefit from the runtime setting. The remaining insert gap to C# did not reliably narrow.

### Which part of the insert changed?

The [previous stock profile](dispatch/final/summary.json) put 13.42 µs of the 25.56 µs gap after task return. On the same SDK, adding [receive clocks](completion/receive-provider.patch) put the largest difference between posting the stream read and resuming Npgsql. This includes outstanding PostgreSQL work, network delivery and scheduling. It does not directly measure kernel arrival or thread pool queue time.

| SDK and socket setting | Stream submission µs | Read wait µs | Reader disposal to caller µs | Total insert gap µs |
|---|---:|---:|---:|---:|
| [689b199c default](completion/receive/summary.json) | 3.65 | 14.73 | 0.25 | 24.08 |
| [689b199c inline](completion/inline/summary.json) | 2.46 | 5.08 | 0.25 | 14.23 |
| [e076acd3 default](completion/after/summary.json) | 4.85 | 16.34 | 0.53 | 25.65 |
| [e076acd3 inline](completion/after-inline/summary.json) | 4.33 | 15.43 | 0.33 | 25.26 |

Each number is the median of 36 paired round differences, SDK minus C#, summed over the order, reservation and outbox inserts per order. The columns are selected intervals and need not sum to the total. The total starts immediately before `ExecuteNonQueryAsync` and ends when the caller resumes. Submission clocks the synchronous portion of `WriteAsync`. Read wait starts when `ReadAsync` returns and ends immediately after its await. Dispatch may overlap the reply. We track that race separately. The last interval runs from the end of reader disposal to the caller, including the provider returning its result.

On 689b199c, 6,911 of 6,912 SDK reads were pending when checked. In 6,911 calls the provider and caller resumed on the same managed thread. Thread IDs alone cannot tell us how long work sat in a queue. Reversing launch order on e076acd3, the wait was again the largest interval. Both clients spent less time waiting with inline completions. The initial 9.85 µs reduction in the gap did not replicate. The final gap differed by just 0.39 µs. We cannot attribute the entire receive interval to the thread pool.

The [spacing control](completion/spacing/summary.json) held the C# SQL fixed and spun until 20 or 50 µs after the preceding write. The 50 µs target reproduced the typical spacing of the first SDK profile. It changed C# receive wait by −0.32 µs and total insert time by +2.90 µs, with increases in 17 and 19 of 36 rounds respectively. This was a noisier run and the SDK spacing rose. Pacing alone did not reproduce a consistent receive penalty. The control changes CPU activity and cannot simulate the work of evaluating transitions.

### SDK change under the default scheduler

[SDK e076acd3](https://github.com/cohesivesystems/cohesive/commit/e076acd362b0ebe46c33297692c36cf6985573af) forwards the existing single-consumer `ValueTask` from each atomic point read and transition. The runtime can pool the six suspended participant state machines per order. Each operation still holds the session through authorization and PostgreSQL completion. The reducer still observes each result before the next operation. Cancellation, conflict detection, command cleanup, full execution evidence and rollback remain in place. The SDK leaves process-wide socket settings alone.

| e076acd3 vs 689b199c | Batch p50 | Batch p99 | Batch orders/s | Pooled p99 | B/order |
|---|---:|---:|---:|---:|---:|
| First | −0.4% | +2.2% | −1.0% | +8.7% | −3.1% |
| Repeat | +1.0% | −2.1% | −2.9% | +9.9% | −2.8% |
| All 12 pairs | +0.7% | −0.8% | −2.2% | +8.7% | −2.9% |

The [first](completion/paired/summary.json) and [repeat](completion/repeat/summary.json) passes exchanged only `Cohesive.Adapters.Postgres.dll` on stock Npgsql. [Combined results](completion/combined.json) weight the 12 launch pairs equally. Each pair rotates the assignment of two identical workers and a third worker on fresh databases. Batch p99 uses 128 orders and pooled p99 uses 768 per worker in a launch. Every pair used fewer bytes on the new adapter. The batch p99 effect reversed direction between passes. Pooled p99 was higher in eight pairs, with a median increase in both passes. Whole-launch throughput was 4.6% lower overall. The same-build median spread was 33–42% on pooled p99. This warranted a longer comparison.

### Isolating the socket setting

The [scheduler comparison](completion/scheduler/summary.json) uses the same executable, SDK and provider in all three workers. It exchanges only `DOTNET_SYSTEM_NET_SOCKETS_INLINE_COMPLETIONS=0` and `=1` across six launch pairs. Each worker reports the setting at startup. Inline completions improved p50 in six pairs and pooled p99 in five. Median batch p50 fell 18.8%, batch p99 fell 28.1%, pooled p99 fell 36.0% and whole-launch throughput rose 25.5%. Allocation increased 0.9%.

[.NET inline completions](https://learn.microsoft.com/en-us/dotnet/core/runtime-config/networking#socket-inline-completions) allow continuations to run on socket event threads. This affects unrelated sockets in the process too. A slow callback can delay other I/O. Keep this setting opt-in for dedicated workers and measure the intended workload before deployment.

### Longer comparison of both changes

Because the short adapter comparisons disagreed on batch and pooled p99, we ran a [four-way follow-up](completion/warm/summary.json). Each launch kept four processes on one database, crossing two SDK revisions with two socket settings. We rotated startup positions across four launches. After eight warmup batches per worker, we measured 32 batches of 128 orders per worker, balancing position and immediate predecessor within blocks of four. Each row below is the median of four within-launch ratios. Pooled p99 covers 4,096 orders per worker per launch.

| Four warm workers | Batch p50 | Batch p99 | Pooled p99 | Orders/s | B/order |
|---|---:|---:|---:|---:|---:|
| Adapter only, default | −0.5% | −5.2% | −8.9% | +2.3% | −2.8% |
| Adapter only, inline | +3.2% | +1.8% | +1.4% | −2.3% | −2.5% |
| Inline only, e076acd3 | −12.5% | −10.9% | −14.5% | +21.8% | +1.6% |
| Inline only, 689b199c | −18.9% | −20.3% | −18.0% | +23.2% | +1.3% |
| e076acd3 inline vs 689b199c default | −14.7% | −18.2% | −17.3% | +22.6% | −1.3% |

With default scheduling, the new adapter had lower pooled p99 in all four longer launches. The 8.7% increase in the shorter comparisons did not reproduce. The allocation saving persisted under both settings. With inline scheduling, adapter-only p99 changed direction across launches. The combination of the new adapter and inline completions beat the previous default on pooled p99, throughput and allocations in all four launches. The runtime setting accounts for most of the latency and throughput gain. Four launches on a shared host cannot establish a small adapter-only latency effect.

### Native order placement on e076acd3

Each outcome run applies the same socket policy to both implementations. Timings include committed readback. All use revision handoff. Reversed runs exchange the order of gate policies. The full trace row reads the serialized evidence. Two independent groups allow stale attempts.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Default](completion/handoff/summary.json) | 5.76 | 9.63 | 1,243 | 40,805 | 5.41 | 7.87 | 1,393 | 13,622 |
| [Default, reversed](completion/handoff-repeat/summary.json) | 5.59 | 8.50 | 1,333 | 40,810 | 4.58 | 6.61 | 1,646 | 13,621 |
| [Inline](completion/inline-handoff/summary.json) | 13.48 | 20.57 | 575 | 41,122 | 9.88 | 15.78 | 788 | 13,776 |
| [Inline, reversed](completion/inline-handoff-repeat/summary.json) | 6.08 | 9.59 | 1,244 | 41,433 | 4.50 | 7.22 | 1,589 | 13,857 |
| [Full trace, default](completion/read-handoff/summary.json) | 5.40 | 8.56 | 1,399 | 45,292 | 4.98 | 8.66 | 1,466 | 13,628 |
| [Two groups, default](completion/handoff-split/summary.json) | 4.04 | 79.88 | 955 | 52,599 | 3.38 | 65.84 | 1,156 | 16,589 |

In paired rounds with the default scheduler the SDK had 16.5%–20.4% higher p50 and 13.3%–26.6% higher p99 than C# and reached 80.7%–87.1% of C# throughput. With inline completions those figures were 27.2%–34.7%, 25.4%–32.0% and 75.1%–75.2%. Ratios use matched rounds and can differ from ratios of the displayed medians. The runs used separate databases at different times. Other containers used about five CPU cores during a spot check in the first inline outcome run. Both implementations slowed down. We retained every trial. Use the crossover for the effect of changing the socket setting.

Handoff cut SDK p99 by 13.5%–23.3% against the ordinary gate with default scheduling. All four outcome runs had zero SDK retries. Independent groups recorded 2,304 SDK retries. [Forced stale-hint recovery](completion/force-conflict/first.json.gz), duplicate creation, rollback and final row checks passed.

[Replay](../../../../cohesive_evals/order_completion.py) covers 503,296 timed orders, including 23,040 instrumented orders, 331,776 native policy comparisons, 55,296 adapter comparisons, 27,648 socket-setting comparisons and 65,536 orders in the longer four-way comparison. Warmups and forced conflict are separate. The diagnostic builds use the [pinned Npgsql source](https://github.com/npgsql/npgsql/tree/d3768398c17877b3a916c3c4d87e8e11698991fc) and [license](dispatch/Npgsql-LICENSE). The initial inline launch setting was recorded from the launch command. The final profiles additionally report the setting inside the process. All end-to-end results use the stock provider. See [measurement and replay](#measurement-and-replay) for setup.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_completion "$probe"
python3.13 -B -m cohesive_evals.order_completion "$probe" --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/completion"
```


## Synchronous insert dispatch

**Removing three fixed version parameters saved 2.21 µs of synchronous dispatch across the three inserts in the controlled profile.** The published adapter retained the previous allocation savings. In 12 uninstrumented launch pairs, bytes/order changed by less than 0.1%, batch p99 fell 2.5%, pooled p99 fell 2.7% and p50 rose 0.3%. Batch throughput rose 2.2% and whole-launch throughput rose 0.4%. The differences were within same-build variation. We found no repeatable end-to-end speedup or p99 regression.

### Where dispatch time went

On [780eed89](https://github.com/cohesivesystems/cohesive/commit/780eed89715141b27506ff90932d5bf34db175d0), the previous adjacent-order profile measured 20.84 µs of excess elapsed time over hand-written C# across three inserts, including 10.06 µs of synchronous Npgsql dispatch. The [new stock-provider profile](dispatch/profile/summary.json) measured 22.58 µs and 7.92 µs respectively. Dispatch starts immediately before `ExecuteNonQueryAsync` and ends when it hands back a task. Command construction and binding by application code precede this interval. Later waiting and resumption are separate.

All diagnostics used eight clients sharing one stock row and a common gate and SDK readback. Only the transaction variant changed between adjacent orders. The schedule rotated by committed stock revision, with equal position and predecessor counts. Each profile contains 3 trials × 12 rounds × 128 orders. The unit of comparison is a median over the orders for one variant in one round. We report medians of within-round differences, which need not add up.

Two disposable builds added timers to the [source revision of Npgsql 10.0.3](https://github.com/npgsql/npgsql/tree/d3768398c17877b3a916c3c4d87e8e11698991fc). The [first](dispatch/layers/summary.json) found 5.11 µs excess around flushing the write buffer and 2.71 µs around encoding. The [second](dispatch/wire/summary.json) split the synchronous part of the underlying stream write from the rest of the flush. These are elapsed intervals including instrumentation and any scheduling delays.

| Three inserts, SDK minus C# | Paired excess µs | SDK slower, rounds |
|---|---:|---:|
| Provider parameter processing | 0.39 | 24/36 |
| Protocol encoding up to flush | 3.70 | 36/36 |
| Synchronous part of stream WriteAsync | 3.51 | 34/36 |
| Reader start through task return | 1.54 | 36/36 |
| Whole dispatch | 10.58 | 35/36 |

The encoding difference tracked the number of parameters. Using fresh commands, short fixture SQL and boxed parameters, reducing the three inserts from 17 parameters to 9 cut dispatch by 6.04 µs with stock Npgsql (31/36 rounds). With provider timers this saved 2.62 µs in encoding alone (36/36). Using C#'s three-argument insert shape inside the SDK still left 3.56 µs extra in stream submission. The timers cannot assign this to kernel work, host scheduling or PostgreSQL.

The other controls did not justify changing command ownership or cancellation. Fresh typed commands added 9.19 µs to dispatch compared with reuse (36/36). Omitting the cancellation token saved only 0.54 µs (21/36). The fixture-only SQL and no-cancellation controls run exclusively in a disposable export.

### Removing a constant from each wire message

[689b199c](https://github.com/cohesivesystems/cohesive/commit/689b199c75dccd39d2fc895e443f9e8820cde4d5) takes advantage of the transition projector's initial version of zero. The atomic create template emits a fixed `0::bigint` and binds the mapped fields directly in column order. This reduces the three inserts from 17 to 14 parameters. The writer fails if the projected initial version ever differs. All application fields, including the tenant, remain parameters. Repository creates, history writes and updates still bind the actual version. The process continues to wait for each database result before advancing.

On adjacent orders with the instrumented provider, changing only the version parameter saved 0.83 µs in provider binding, 1.21 µs in encoding, and 2.21 µs across dispatch (29/36 rounds). The 0.07 µs change in stream submission was inconclusive. The [final stock-provider check](dispatch/final/summary.json) uses the published implementation, including direct field binding. The final two-arm diagnostic on stock Npgsql measured a 25.56 µs insert gap to C#, including 8.73 µs in dispatch and 13.42 µs after task return. The earlier 20.84 µs came from a different run and schedule. Only the within-run variation of the version parameter isolates its effect. We cannot conclude that the overall gap to C# narrowed.

### Direct comparison with the previous SDK

Only `Cohesive.Adapters.Postgres.dll` changed in the [first comparison](dispatch/paired/summary.json) and [repeat](dispatch/repeat/summary.json). We used the same three-worker design and six rotations as the [interpreter study](#comparing-sdk-revisions-directly), with both assignments of the duplicated library on fresh databases. The [combined estimate](dispatch/combined.json) weights the 12 launch pairs equally. Batch p99 uses 128 orders and pooled p99 uses 768 per worker within a launch.

| 689b199c vs 780eed89 | Batch p50 | Batch p99 | Batch orders/s | Pooled p99 | B/order |
|---|---:|---:|---:|---:|---:|
| First | −2.8% | −2.0% | +2.2% | +2.4% | −0.05% |
| Repeat | +1.4% | −3.3% | +0.5% | −2.7% | +0.005% |
| All 12 pairs | +0.3% | −2.5% | +2.2% | −2.7% | −0.03% |

The two passes used the same binaries. Batch p99 was lower in eight pairs and pooled p99 in seven. Duplicate workers using the same DLL differed by 20–29% on batch p99. P50 and pooled p99 changed direction on the repeat. These results cannot exclude a small regression.

### Native order placement on 689b199c

Both implementations use revision handoff. Each row includes the committed readback. The second outcome run reversed the policy schedule.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Outcome](dispatch/handoff/summary.json) | 4.85 | 7.72 | 1,558 | 41,992 | 4.22 | 6.21 | 1,774 | 13,610 |
| [Reversed](dispatch/handoff-repeat/summary.json) | 4.66 | 6.14 | 1,668 | 41,996 | 3.84 | 5.36 | 2,093 | 13,621 |
| [Full trace](dispatch/read-handoff/summary.json) | 4.70 | 6.78 | 1,610 | 46,474 | 4.20 | 5.57 | 1,837 | 13,618 |
| [Two groups](dispatch/handoff-split/summary.json) | 2.73 | 53.14 | 1,520 | 53,956 | 2.36 | 45.63 | 1,763 | 16,599 |

Across the two outcome runs, paired SDK p50 was 15.7–17.7% higher than C#, p99 was 13.3–18.4% higher, throughput was 81.9–86.5% of C# and allocation was about 3.08× C#. Against an ordinary gate on this SDK, handoff cut p99 by 16.9–17.3%, increased throughput by 15.6–17.9% and saved 3.6–3.7% of allocations. Each outcome pass reused 4,572 revisions in 4,608 orders with zero SDK retries. Two independent groups produced 2,304 retries. Full evidence checks and [forced stale-hint recovery](dispatch/force-conflict/first.json.gz) passed.

[Replay](../../../../cohesive_evals/order_insert_dispatch.py) covers 294,912 timed orders, comprising 18,432 diagnostic orders, 221,184 policy comparisons and 55,296 direct comparison orders. Warmups and the forced conflict are separate. All end-to-end runs used the stock Npgsql binary. For fresh diagnostics the collector verifies the upstream archive SHA-256, builds the [instrumentation](dispatch/npgsql.patch) and [stream clocks](dispatch/socket-provider.patch) in separate trees and substitutes the resulting DLL only in those two diagnostic clients. See the [Npgsql license](dispatch/Npgsql-LICENSE) and [measurement setup](#measurement-and-replay). The first draft of the stream probe failed to compile because it also edited an update template. It produced no measurements. The archived patch targets inserts only. A missing checkout revision also stopped the first launch of the final diagnostic before setup. The completed run used the pinned commit.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_insert_dispatch "$probe"
python3.13 -B -m cohesive_evals.order_insert_dispatch "$probe" --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/dispatch"
```

## Atomic PostgreSQL inserts

**Atomic creation now skips three unused result rows per order.** In the direct comparison with dc3ab6e9, allocation fell 0.8% across 12 launch pairs, with fewer bytes in 10 pairs. Batch p99 fell 3.3% and pooled p99 fell 1.1%. P50 moved −0.5% and batch throughput +0.8%. Whole-launch throughput moved −0.7%. The timing differences were smaller than same-build variation. We found no repeatable p99 regression or end-to-end speedup.

### Isolating the cost of a returned row

Orders, reservations and outbox entries use a common atomic creation path. Before this change each insert returned `xmin`, Npgsql read the scalar and the repository built a persisted snapshot. The atomic process only consumed the transition decision. [SDK 780eed89](https://github.com/cohesivesystems/cohesive/commit/780eed89715141b27506ff90932d5bf34db175d0) prepares the same columns and conflict target without `RETURNING` for these creates. One affected row means success, zero means a conflict and any other count is an error. Authorization still sees the complete candidate before any write. Each step still waits for the database before advancing the process. Repository and history writes that need a snapshot still return the concurrency token.

A [four-way diagnostic](inserts/profile/summary.json) on [dc3ab6e9](https://github.com/cohesivesystems/cohesive/commit/dc3ab6e92e236f8831108d7c1db98b1687f9dd62) alternated the following variants in one process and database per trial. Each took every position and followed each other variant once per four-round block. All eight clients shared a single SKU. Timers ran around each Npgsql execution call. The [driver](insert.patch) reset PostgreSQL statement counters after fixture setup and read them before verification. Each batch required exactly 128 calls and 128 inserted rows for each table.

| Diagnostic | Order µs | Reservation µs | Outbox µs | All three µs | PostgreSQL execution µs |
|---|---:|---:|---:|---:|---:|
| SDK scalar, return and decode xmin | 50.4 | 50.2 | 54.8 | 164.9 | 28.9 |
| SDK drain, return xmin and consume the command count | 53.6 | 50.9 | 54.0 | 162.3 | 29.1 |
| SDK count, omit the returned row | 49.0 | 45.7 | 55.5 | 157.4 | 28.2 |
| Hand-written C# | 51.1 | 46.7 | 44.6 | 147.7 | 27.3 |

Client columns are medians of batch medians, including the per-order sum of all three calls. The server column summarizes batch means from `pg_stat_statements`. Paired differences use the median within 36 matched rounds. These estimators need not add up. In particular, subtracting the server column from the client column cannot identify network latency.

* In paired batches the outbox had the largest individual gap (13.3 µs), followed by reservations (10.0 µs) and orders (6.9 µs). Total excess was 39.1 µs in client calls and 1.0 µs in recorded server execution.
* Switching from scalar to drain saved only 0.6 µs across three calls. Dropping the row with the **same nonquery API** saved 5.8 µs in the paired median and won 26/36 rounds. The full scalar-to-count change saved 7.6 µs and 366 B/order. It won 26/36 insert timings and all 36 allocation comparisons.

The [adjacent-order diagnostic](inserts/adjacent/summary.json) changed the transaction variant every order, rotating by committed stock revision. The gate and order readback stayed on the SDK. Each batch contained 32 orders per variant. We measured the synchronous time through the return of each Npgsql task and the remaining elapsed time until its await resumed. Statement statistics were off in this run.

| Median paired difference across 36 rounds | Three calls µs | Through task return µs | After task return µs |
|---|---:|---:|---:|
| Scalar minus C# | 36.33 | 10.98 | 24.78 |
| Drain minus count | 17.06 | 1.52 | 13.02 |
| Scalar minus count | 13.16 | 0.90 | 11.97 |
| Count minus C# | 20.84 | 10.06 | 14.17 |

**Most of the measured gap was after task return.** This interval includes database, socket, provider and scheduling time. The profile cannot separate those costs further. The order insert now had the largest difference (18.47 µs), so the ranking by table was unstable. The shared result shape was the consistent target. Omission of the result row beat draining it in 33/36 rounds. Scalar to count saved 13.16 µs in the paired median and improved 31/36 rounds. Draining alone was 2.14 µs slower than scalar. These diagnostic variants do not enter the end-to-end estimates.

### Comparing the adapter revisions

The [first crossover](inserts/paired/summary.json) and [repeat](inserts/repeat/summary.json) used the same uninstrumented driver, changing only `Cohesive.Adapters.Postgres.dll`. The worker reports the loaded adapter digest. As in the [previous comparison](#comparing-sdk-revisions-directly), three warm workers rotate through all six execution orders per launch. Two use identical bits, reversing the duplicated version on a fresh database. The [combined result](inserts/combined.json) weights 12 launch pairs equally. Pooled p99 uses 768 orders per worker per launch. Duplicate spread measures unsigned variation between workers with the same DLL.

| 780eed89 vs dc3ab6e9 | Batch p50 | Batch p99 | Batch orders/s | Pooled p99 | B/order |
|---|---:|---:|---:|---:|---:|
| First | −2.0% | −4.0% | +3.7% | −1.1% | −0.8% |
| Repeat | +0.3% | +0.9% | −0.8% | −0.4% | −0.7% |
| All 12 pairs | −0.5% | −3.3% | +0.8% | −1.1% | −0.8% |

The repeat reversed the batch timing changes. Batch p99 fell in seven of twelve pairs. Same-build batch p99 spread was 41.2% and 21.4% in the two passes. This experiment cannot exclude small regressions. The allocation direction agreed in both passes and in the separate result-shape diagnostic.

### Native order placement on 780eed89

The two outcome runs reversed policy order. Both implementations use revision handoff here. Each measured order includes committed order readback.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Outcome](inserts/handoff/summary.json) | 5.97 | 10.70 | 1,215 | 41,997 | 4.69 | 6.94 | 1,614 | 13,611 |
| [Reversed](inserts/handoff-repeat/summary.json) | 6.63 | 10.59 | 1,102 | 41,975 | 5.57 | 8.17 | 1,361 | 13,607 |
| [Full trace](inserts/read-handoff/summary.json) | 6.64 | 11.40 | 1,076 | 46,459 | 5.90 | 8.91 | 1,255 | 13,617 |
| [Two groups](inserts/handoff-split/summary.json) | 6.57 | 120.26 | 597 | 53,902 | 5.42 | 106.61 | 707 | 16,582 |

On median within-round ratios in the two outcome runs, SDK p50 was 18.0–19.8% higher than C#, throughput was 81.2–84.3% of C#, p99 was 15.1–24.1% higher and allocation was about 3.09× C#. Absolute times were higher for both implementations than in the prior archive. The crossover above isolates the SDK change under the same conditions.

On **this SDK**, revision handoff still cut p50 by 13.1–14.0% and p99 by 9.8–12.5%, increased throughput by 12.2–16.8% and saved 3.7% of allocations versus the ordinary gate. Both outcome runs reused 4,572 revisions in 4,608 SDK orders without retries. Full trace consumption passed. Two independent groups produced 2,304 SDK retries. The forced conflict verified rejection of a stale hint and a fresh read before retry. All batches checked the committed rows, inventory and tenant isolation.

The [replay](../../../../cohesive_evals/order_inserts.py) covers 299,520 timed orders. The two diagnostics checked 18,432 and 4,608 orders, four policy runs checked 221,184 and the adapter comparisons checked 55,296. Warmups and the [forced external conflict](inserts/force-conflict/first.json.gz) are separate. See [measurement and replay](#measurement-and-replay) for prerequisites.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_inserts "$probe"
python3.13 -B -m cohesive_evals.order_inserts "$probe" --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/inserts"
```

## Shared-SKU process execution

Eight clients share one stock row. Saving time inside the transaction helps the other callers waiting to write it. The largest measured SDK cost above hand-written C# was **25.4 µs per order in the process interpreter** outside the six PostgreSQL participant calls. Removing per-operation closures, pooling private asynchronous suspensions and copying ordered bindings directly into immutable snapshots saved about **4.1 KB per order**. The latency and throughput effects were smaller than the variation between duplicate workers.

### Where the time went

The [outer profile](reducer/profile/summary.json) on [f0b8c636](https://github.com/cohesivesystems/cohesive/commit/f0b8c63637c8ec4942823917778c526026dd2147) measured a 94.9 µs paired transaction gap. With [nested timers](reducer/deep/summary.json) the SDK transaction took 602 µs versus 508 µs for C#, a paired gap of 95.8 µs. Each value summarizes 36 batch medians. Differences are paired within rounds, so the medians need not add up.

| Interval inside one attempt | SDK µs | C# µs | Paired excess µs |
|---|---:|---:|---:|
| Open and begin | 1.1 | 1.3 | −0.2 |
| Two locking reads | 142.1 | 132.8 | 9.3 |
| Four writes | 233.1 | 219.5 | 18.5 |
| Transition decisions and projection | 16.7 | — | 16.7 |
| PostgreSQL commit | 153.7 | 149.6 | 4.3 |
| Remaining work | 49.0 | 5.0 | 44.2 |

Of the 49.0 µs remaining, 25.4 µs elapsed in reduction outside participant calls, 13.9 µs inside participants outside the measured database and preparation steps, and 9.2 µs at the transaction boundary. The 25.4 µs included 5.3 µs evaluating expressions, 2.4 µs inside the measured value validator and 17.5 µs of other work including dispatch, continuations, result checks and token updates. These are elapsed intervals including scheduling. They do not isolate CPU or attribute the whole residual to a single function. The larger wait for a turn (4.21 vs 3.64 ms) amplifies the transaction gap.

The [candidate diagnostic](reducer/after/summary.json) was slower across both implementations. Even unchanged C# went from 508 to 797 µs. We retained the run and used a [separate interleaved diagnostic](reducer/intervals/summary.json) to compare the two SDKs. Reduction was 5.1% shorter and the coordination portion 7.0% shorter, both in four of six launch pairs. Duplicate workers differed by 18.3% and 22.4% respectively. Timers run only on serialized attempts in disposable builds. The instrumented runs do not enter end-to-end estimates.

### Comparing SDK revisions directly

Only `Cohesive.Processes.dll` changed between workers, from f0b8c636 to [dc3ab6e9](https://github.com/cohesivesystems/cohesive/commit/dc3ab6e92e236f8831108d7c1db98b1687f9dd62). Each fresh database had three warm processes, two on the same DLL. All six orders of the three workers ran in each launch. We compared the singleton with the geometric mean of the duplicates in candidate/control order, took the median of the six rounds, then combined opposite duplicate assignments geometrically. Each pass reports the median across six launch pairs. Pooled p99 uses all 768 timed orders per worker in a launch. Duplicate spread is the unsigned ratio of the two same-build workers, a descriptive measure of variation.

| Candidate vs previous SDK | Batch p50 | Batch p99 | Batch orders/s | Pooled p99 | B/order |
|---|---:|---:|---:|---:|---:|
| [First](reducer/paired/summary.json) | −1.3% | −1.0% | +3.5% | +1.4% | −8.8% |
| [Repeat, same binaries](reducer/repeat/summary.json) | +2.4% | +7.0% | −2.9% | −8.2% | −8.8% |
| [Median of all 12 launch pairs](reducer/combined.json) | +0.2% | +2.8% | −0.2% | −4.9% | −8.8% |

Allocated bytes per order decreased in **12 of 12 pairs**. The two passes disagreed on the direction of every timing metric. Same-build spread was 17.8–17.9% for batch p50 and 30.3–32.5% for batch p99. The experiment did not establish an end-to-end speedup or rule out a small tail regression. The policy comparison below checks how much of the earlier handoff benefit remains.

### Native comparison with C#

Both arms used the same revision handoff policy. These are medians on dc3ab6e9, with order readback included. Both outcome passes used one local coordinator. The repeat reversed the policy schedule.

| Eight clients, one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Outcome](reducer/handoff/summary.json) | 4.79 | 6.49 | 1,607 | 42,357 | 3.99 | 5.52 | 2,000 | 13,621 |
| [Reversed](reducer/handoff-repeat/summary.json) | 4.70 | 6.40 | 1,637 | 42,360 | 3.66 | 5.37 | 2,120 | 13,620 |
| [Full trace](reducer/read-handoff/summary.json) | 4.99 | 6.92 | 1,542 | 46,841 | 4.28 | 5.85 | 1,783 | 13,614 |
| [Two groups](reducer/handoff-split/summary.json) | 2.55 | 48.06 | 1,637 | 54,358 | 2.23 | 42.12 | 1,896 | 16,607 |

On median within-round ratios in the outcome passes, SDK p50 was 20.8–25.3% higher, throughput was 78.5–81.3% of C#, p99 was 18.4–19.4% higher and allocations were 3.11× C#. Compared with the ordinary gate on **the same new SDK**, handoff still lowered p50 by 13.8–14.0% and p99 by 13.5–17.1%, raised throughput by 16.8–17.1% and saved about 3.6% of allocated bytes. Each pass reused 4,572 revisions in 4,608 orders with zero retries. Two independent groups incurred 2,304 SDK retries. The [external conflict check](reducer/force-conflict/first.json.gz) still rejected a stale hint and verified a clean retry. All runs checked stored rows and inventory.

[Replay and collection](../../../../cohesive_evals/order_reduction.py) cover 470,016 timed orders across four native policy runs, three profiles and three crossovers. This excludes warmup and the forced conflict. See [measurement and replay](#measurement-and-replay) for setup.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_reduction "$probe"
python3.13 -B -m cohesive_evals.order_reduction "$probe" --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/reducer"
```

## Shared-SKU median latency

**The local gate trades a long retry tail for a predictable wait.** Eight clients sharing one stock row took turns reading its revision and committing their order. On [SDK dd7353f6](https://github.com/cohesivesystems/cohesive/commit/dd7353f6ff3de08b3944c1f066021fb846f9e6ea), the [phase profile](queue/summary.json) showed 6.73 ms p50 overall, with 5.76 ms median waiting, 0.120 ms reading stock, 0.699 ms in the transaction and 0.107 ms reading back the order. These are medians of batch medians and need not add up. Waiting accounted for 85.6% of summed request time. The [profile](queue.patch) recorded all 27,648 timed orders separately. Uncontended semaphore waits can complete within one clock tick.

### Shortening the time each writer holds the gate

[OptimisticWriteGate](https://github.com/cohesivesystems/cohesive/blob/f0b8c63637c8ec4942823917778c526026dd2147/src/Cohesive.Storage/OptimisticWriteGate.cs) lets the next queued writer reuse a committed revision as its expected version. In this fixture, success advances the matched revision by exactly one. The [driver](handoff.patch) publishes that value only after a successful commit. It skips only the preliminary version lookup. The transaction still locks stock, authorizes access and validates quantity, order identity and expected revision. The previous holder's revision is consumed once and disappears when the key goes idle. Failure publishes nothing. A retry always reads stock again.

Use this opt-in policy only when the caller knows the committed version and needs no other data or authorization from the preliminary read. Callers must share a coordinator and key by resource and authority scope. C# uses the same rule with a waiting count and revision slot alongside its preallocated semaphore. Both implementations keep order readback outside the gate but inside timing.

### Paired native runs

Both policies used SDK [f0b8c636](https://github.com/cohesivesystems/cohesive/commit/f0b8c63637c8ec4942823917778c526026dd2147). Each cell shows the ordinary gate → revision handoff. In each of 36 rounds per scenario and run, both policies ran on fresh fixture data in the same process and database. The driver varied the policy order independently of the SDK/C# order. The repeat reversed the policy schedule. The [analysis](../../../../cohesive_evals/order_handoff.py) summarizes batch medians, batch p99s, throughput and B/order by their medians. Percentage changes and SDK/C# comparisons use median within-round ratios. Four runs checked 221,184 timed orders.

| Eight clients sharing one SKU | SDK p50 ms | SDK p99 ms | SDK orders/s | SDK B/order | C# p50 ms | C# p99 ms | C# orders/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| [One gate](handoff/summary.json) | 5.35 → 4.71 | 7.26 → 6.32 | 1,429 → 1,632 | 48,102 → 46,471 | 4.63 → 3.45 | 6.45 → 5.49 | 1,646 → 2,167 |
| [Reverse order](handoff-repeat/summary.json) | 5.71 → 5.02 | 8.64 → 6.97 | 1,330 → 1,527 | 48,108 → 46,479 | 4.94 → 4.23 | 6.86 → 5.58 | 1,547 → 1,831 |
| [Full trace](read-handoff/summary.json) | 5.43 → 4.77 | 7.87 → 6.61 | 1,384 → 1,548 | 52,566 → 50,956 | 4.77 → 3.94 | 6.64 → 5.49 | 1,611 → 2,024 |
| [Two groups](handoff-split/summary.json) | 2.63 → 2.52 | 48.74 → 47.78 | 1,517 → 1,656 | 61,345 → 59,737 | 2.25 → 2.20 | 43.26 → 41.76 | 1,782 → 1,900 |

With one group, p50 fell **11.8% and 13.9%** (35/36 and 34/36 rounds). P99 fell 15.3% and 15.2%, throughput rose 13.7% and 17.6%, and allocation fell 3.4% in both passes. The SDK reused 4,572 revisions across 4,608 orders per pass. Each batch started with a fresh stock read. There were no retries. Full evidence access retained the improvement. At eight independent SKUs there were no handoffs and the SDK added 29 and 9 B/order in the two passes.

The coordinated median is still higher than the earlier ungated 1.09–1.24 ms. All eight callers share a serialized transaction path, so several other orders can complete during one caller's wait. Equivalently coordinated C# also improved. The SDK reached 75–79% of its throughput, 1.22–1.37× its p50 and 1.17–1.22× its p99 in the two outcome passes.

### External writers and stale hints

Two independent groups still produced 2,304 SDK retries with each policy. No handed-off revision went stale in that schedule. To exercise that case, a separate [untimed test](force-conflict.patch) queued another SDK caller, passed it revision 1 and committed a C# order outside the coordinator. The SDK rejected the stale input without placing its order or changing stock, dropped the hint and read revision 2. The [fresh retry](force-conflict/first.json.gz) succeeded. Exact inventory, tenant isolation, orders, reservations and outbox checks passed. All timed runs retained the original behavior checks and post-batch assertions.

Reproduce from the eval repository root with the setup described under [measurement and replay](#measurement-and-replay). The fresh command exports the two pinned commits and writes each run to a new directory.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_handoff "$probe"
python3.13 -B -m cohesive_evals.order_handoff "$probe" --sdk "$COHESIVE_SDK" --work "$(mktemp -d)/handoff"
```

## Inventory contention and stale retries

**Coordinating each local stock read and commit eliminated stale retries among eight callers sharing one SKU.** This is an opt-in scheduling policy. It substantially reduced p99 and allocation under contention, at the cost of a higher p50. It leaves the transaction, process definition, evidence and database concurrency checks unchanged.

### Where time went

The [diagnostic driver](stale.patch) on SDK [7d32e8c8](https://github.com/cohesivesystems/cohesive/commit/7d32e8c80f7e27fae29fd2baec7ef232bd01deda) timed each revision read and each entire `Commit` call. A stale attempt read a revision that another transaction advanced before the debit. The commit interval includes the transaction, locking stock read, order lookup, process decisions and completion. The [prior database profile](#shared-sku-latency-and-throughput) measured the locking read separately. Those overlapping measurements cannot be added.

[Profile of 27,648 timed orders](stale/summary.json), eight clients on one SKU below. Each percentage is the median of 36 batch fractions. For the full batch we divided summed phase time by summed request time. For the tail we used the phase time of the actual latency-ranked p99 request. The remainder includes successful reads, successful commits, readback and loop overhead.

| Implementation | Stale retries | Retries at p99 | Stale revision reads | Stale commits | Stale commits at p99 |
|---|---:|---:|---:|---:|---:|
| SDK | 15,194 | 82 | 3.4% | 78.2% | 95.2% |
| C# | 15,148 | 82.5 | 3.7% | 78.2% | 94.8% |

### Scope and controls

The [scheduling driver](admission.patch) uses [KeyedAsyncLock](https://github.com/cohesivesystems/cohesive/blob/dd7353f6ff3de08b3944c1f066021fb846f9e6ea/src/Cohesive.Storage/KeyedAsyncLock.cs) from SDK [dd7353f6](https://github.com/cohesivesystems/cohesive/commit/dd7353f6ff3de08b3944c1f066021fb846f9e6ea). Callers share a lock instance and key by tenant and SKU. Each attempt acquires the lease before reading the expected revision, releases after commit or failure, then retries or reads back the order outside the lease. Waiting and acquisition are timed. Callers can wait without occupying a database connection. Separate keys remain independent. Queue order has no fairness guarantee.

For example, the SDK worker scopes a single attempt like this.

```csharp
Outcome outcome;
using (await gate.AcquireAsync(("local", request.Sku)))
{
    var stock = await store.ReadStock(request.Sku)
        ?? throw new InvalidDataException("Missing SKU");
    outcome = await store.Commit(request with { Expected = stock.Revision });
}
// Keep the existing stale retry limit, failure handling and order readback here.
```

C# gets the same scheduling policy with preallocated `SemaphoreSlim` instances for the known fixture keys. Zero groups bypasses coordination for both arms. One group shares a single coordinator among all clients. Two groups split workers by parity, sharing the database and connection pool while coordinating independently. This exercises uncoordinated writes inside a single process. Separate hosts can still conflict. All variants retain the explicit stale result, invalid input, missing stock, replay, duplicate, rollback, conflict and last-unit race checks without a gate. Every timed batch verifies exact inventory and revision, tenant isolation and the order, reservation and outbox rows.

Eight runs on the same SDK checked **221,184 timed orders**. We reused one binary per evidence policy. The full trace variant materializes process evidence on every attempt. The second outcome pass reversed the launch order. The table shows eight clients sharing one SKU. Each row covers 4,608 placements per implementation. Retries are totals. All other values are medians over 36 batches, including each batch's p99. Comparisons between policies use separate launches. SDK/C# ratios in the linked reports are paired within rounds.

| Gate groups | SDK retries | SDK retries at p99 | SDK p50 ms | SDK p99 ms | C# p99 ms | SDK orders/s | C# orders/s | SDK B/order | C# B/order |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| [None](optimistic/summary.json) | 13,952 | 81 | 1.09 | 134.94 | 123.16 | 804 | 904 | 124,513 | 32,871 |
| [One](admitted/summary.json) | 0 | 0 | 6.11 | 9.32 | 7.45 | 1,196 | 1,467 | 48,119 | 15,491 |
| [Two](split/summary.json) | 2,304 | 16 | 3.18 | 57.80 | 48.72 | 1,168 | 1,565 | 61,319 | 18,426 |
| [None, repeat](optimistic-repeat/summary.json) | 14,517 | 82.5 | 1.24 | 144.18 | 126.90 | 750 | 862 | 128,285 | 32,568 |
| [One, repeat](admitted-repeat/summary.json) | 0 | 0 | 5.86 | 9.19 | 7.36 | 1,295 | 1,513 | 48,103 | 15,498 |
| [Two, repeat](split-repeat/summary.json) | 2,304 | 16 | 3.04 | 59.48 | 46.81 | 1,227 | 1,563 | 61,317 | 18,426 |
| [None, full trace](read-optimistic/summary.json) | 15,054 | 85 | 1.57 | 173.05 | 149.58 | 627 | 750 | 145,456 | 32,583 |
| [One, full trace](read-admitted/summary.json) | 0 | 0 | 6.39 | 9.02 | 7.43 | 1,191 | 1,469 | 52,596 | 15,500 |

With one gate, SDK p99 fell **93.1% and 93.6%**, throughput rose **48.8% and 72.7%** and allocation fell **61.4% and 62.5%**. The median order took longer because competing workers now wait before the version read. Two independent groups retained 2,304 retries per pass. Even a single local coordinator still needs the stale check when another writer can change stock. With gates on both implementations, paired SDK throughput reached 83.9% and 84.5% of C#, with p99 at 1.20× and 1.23× C#.

At eight independent keys the extra coordination raised SDK allocation from 48,159 to 48,313 B/order and from 48,169 to 48,319 on repeat. This keeps most of the previous trace savings relative to about 49,950 B/order before trace compaction. Full evidence access at independent keys used 52,789 B/order versus 52,666 without the gate. All timing results are specific to this workload and machine.

## Shared-SKU latency and throughput

**The earlier shared-SKU slowdown did not reproduce under normal benchmark settings.** With eight clients sharing one inventory row, the new process trace used 4.6% fewer bytes per order in a direct SDK comparison. Batch p99 fell 2.3% and throughput fell 0.35%. Both timing changes were smaller than the typical differences between identical binaries. We kept the trace optimization in [#952](https://github.com/cohesivesystems/cohesive/pull/952) unchanged. There is still a gap to C# and a separate slowdown when profiling PostgreSQL.

### Direct comparison

The [worker patch](contention.patch) keeps the placement loop, behavioral checks, readback and exact post-batch assertions. We varied only `Cohesive.Processes.dll` between [27b3aede](https://github.com/cohesivesystems/cohesive/commit/27b3aede80db0ea16008b4ea8b86c62ebc591ffc) and [7d32e8c8](https://github.com/cohesivesystems/cohesive/commit/7d32e8c80f7e27fae29fd2baec7ef232bd01deda). Three warm SDK processes shared one Linux container and one fresh PostgreSQL database per launch. Two loaded the same library. The third loaded the other revision. Only one process ran at a time. Each batch reset the tables, then placed 128 orders from eight clients against one SKU. The [manifest](contention/inputs.json) pins the builds and each process reported its loaded library hash.

After two warmups we used all six process orders once, then exchanged the duplicated revision on a fresh database. The [analysis](../../../../cohesive_evals/order_contention.py) divides the singleton by the geometric mean of its two controls, inverting when necessary to report candidate/control. For batch metrics it takes the median across the six rounds. It combines the two opposite layouts geometrically and reports the median of six pairs. Pooled p99 ranks all 768 orders per process. Aggregate throughput divides 768 by total batch time. The duplicate spread is the median larger/smaller same-build ratio within launches, before combining opposite layouts. It describes variability and is not a confidence interval.

The first wave contained four plain pairs and two profiled pairs. To check the difference between them, a second wave reversed the launch sequence within each pair and switched profiling on or off for each schedule. Both waves are included. We kept PostgreSQL statement instrumentation out of the primary estimate.

[Results from 55,296 timed orders](contention/summary.json), half per condition. Each row shows candidate/control. The spread columns use the same batch metrics on identical binaries.

| Condition | Batch p99 | Batch throughput | Pooled p99 | Aggregate throughput | B/order | p99 spread | Throughput spread |
|---|---:|---:|---:|---:|---:|---:|---:|
| Plain | 0.977× | 0.996× | 0.982× | 1.008× | 0.954× | 1.102× | 1.089× |
| Statement profiling | 1.021× | 0.986× | 1.060× | 0.969× | 0.953× | 1.127× | 1.150× |

Plain pooled p99 improved in four of six pairs and aggregate throughput improved in three. With `pg_stat_statements` enabled, aggregate throughput was lower in **all six pairs**. Pooled p99 rose in five. The locking stock query took 5.6% longer per attempt in that comparison, while attempts per order changed by only −0.1%. This is a repeatable signal in the instrumented sample. The two conditions ran at different times, so the results cannot establish whether instrumentation caused the difference or exclude a small SDK effect.

In profiled batches the stock `SELECT … FOR UPDATE` accounted for 71.8% of summed client request time on both builds (median across workers). This includes server execution and waiting. We reset counters before each batch and checked one stock hit and one order miss per attempt. Workers averaged about 4.2 attempts per order, but the requests at batch p99 typically took 83–84 attempts. Repeated contention amplifies small changes in time per attempt. The profiler cannot separate time waiting for a lock from time executing the statement.

### Native reruns against C#

Eight additional runs checked **221,184 timed orders** across the ordinary three scenarios. Each cell shows control → candidate. Ratios are medians of 36 within-round SDK/C# pairs per scenario. The repeated runs used the same binaries in reverse launch order on fresh databases.

| Eight clients sharing one SKU | SDK B/order | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|---:|
| Outcome | [138,969](sku-control/summary.json) → [128,746](sku-current/summary.json) | 4.17× → 3.92× | 1.22× → 1.06× | 1.16× → 1.09× | 0.84× → 0.93× |
| Full trace | [150,994](read-sku-control/summary.json) → [140,455](read-sku-current/summary.json) | 4.57× → 4.23× | 1.14× → 1.09× | 1.19× → 1.08× | 0.86× → 0.91× |
| Outcome repeat | [132,782](sku-control-repeat/summary.json) → [128,187](sku-current-repeat/summary.json) | 3.97× → 3.90× | 1.12× → 1.12× | 1.17× → 1.14× | 0.85× → 0.87× |
| Full trace repeat | [146,964](read-sku-control-repeat/summary.json) → [145,107](read-sku-current-repeat/summary.json) | 4.46× → 4.41× | 1.09× → 1.18× | 1.18× → 1.25× | 0.86× → 0.85× |

Both outcome reruns reversed the earlier relative slowdown. Reading the complete trace on every attempt gave opposite results across passes. Absolute rates also moved for the unchanged C# control. For example, in the outcome repeat C# rose from 810 to 879 orders/s between the candidate and control launches, while the SDK rose from 707 to 765. At eight independent clients the SDK fell from 49,952 to 48,161 B/order and from 49,953 to 48,154 on repeat. With full trace reads it fell from 54,387 to 52,635 and from 54,406 to 52,643.

## Deferred process trace storage

At eight independent clients, the outcome workload fell from **49,934 to 48,142 B/order** (3.6%). The paired allocation ratio fell from **3.255× to 3.139× C#**. The same control binary measured 3.26× in the prior study. Hand-written Npgsql used 15,339 B/order, leaving a 32.8 KB gap. With full process evidence read on every attempt, allocation fell from 54,361 to 52,627 B/order (3.2%). The outcome workload now allocates 84.8% less than the initial 317,340 B/order.

### Attribution

For each arm we summed EventPipe weights by allocation type, divided by 16,384 placements and subtracted C# from the SDK. The [baseline SDK](storage/profile/sdk.json.gz) and [C#](storage/profile/csharp.json.gz) ran at eight clients on independent SKUs. Grouping by the first two components of the nearest recognized Cohesive frame attributed about 19,271 B/order to `Cohesive.Processes` and 10,294 to `Cohesive.Transitions`. Npgsql accounted for 8,940 B/order in the SDK and 16,948 in C#. The group totals overlap the allocation types below.

**Deferred process trace blocks were the largest single sampled excess type.** All baseline `Block` samples came from trace append or its inlined caller. The [candidate profile](blocks/profile/sdk.json.gz) moved these blocks below portable values. Both profiles use published SDK builds. Sampling estimates serve to rank costs. The native trials below measure total allocation independently.

| SDK allocation type | [Control](storage/profile/summary.json) B/order | [Candidate](blocks/profile/summary.json) B/order |
|---|---:|---:|
| Process trace blocks | 2,720 | 911 |
| Portable values | 2,433 | 2,296 |
| Token objects | 1,828 | 1,926 |

### Storage and evidence

A successful order recorded 11 node entries, six operation completions, four branch selections, ten advances and a terminal event. [SDK 7d32e8c8](https://github.com/cohesivesystems/cohesive/commit/7d32e8c80f7e27fae29fd2baec7ef232bd01deda) shares attribution when adjacent events have the same token, node and source references. For example, entering the inventory debit, completing it and advancing across an edge can share a slot. Entry and advance markers record events that actually occurred. The reader never infers a missing event from the plan. Unexpected payloads remain separate, and protected records keep their original fields. Expansion checks the recorded count and publishes one immutable result.

The [buffer counter](Blocks.cs.in) replays the verified order's 32 events on .NET 10.0.13, macOS arm64. A [diagnostic-only change](blocks.patch) grants the probe internal access in an exported SDK build. After 1,024 warmups, the counter measures 16,384 synchronous constructions with prebuilt inputs. It checks every expanded record for equality outside the measurement. The fragmented control assigns a different token to each event. The retained control passes every original record through the complete-record path. Both exclude input construction.

| Bytes per buffer, including the header | [Control](blocks-control/buffer/summary.json) | [Candidate](blocks/buffer/summary.json) |
|---|---:|---:|
| Empty | 56 | 56 |
| Placement | 2,808 | 1,016 |
| Fragmented | 2,808 | 2,616 |
| Complete records | 2,808 | 2,616 |

The placement saved **1,792 bytes (63.8%)**, using three blocks instead of eight. Savings fall to 192 bytes without sharing. The [process evidence](blocks/trace-reads/summary.json) matched the [control](storage/trace-reads/summary.json) across 128 deterministic placements per revision. First access still allocated 4,472 bytes and repeated access allocated zero. The complete serialized [four transition decisions' evidence](blocks/objects/summary.json) also matched the [control](storage/objects/summary.json) across eight verified orders per revision.

### Native Linux comparison

Eight runs verified **221,184 timed orders** in 24 trials. Cells show control → candidate. Each ratio is the median of 36 within-round SDK/C# pairs per scenario per run. Lower allocation and latency ratios are better. Higher throughput ratios are better. Retry counts are SDK totals across all three trials. The repeat reversed the SDK launch order with identical binaries in new processes and databases.

| Workload | Clients / SKUs | SDK B/order | Allocation | p50 | p99 | Throughput | SDK retries |
|---|---|---:|---:|---:|---:|---:|---:|
| Outcome | 1 / 1 | [49,415](blocks-control/summary.json) → [47,624](blocks/summary.json) | 3.26× → 3.14× | 1.17× → 1.19× | 1.26× → 1.29× | 0.83× → 0.83× | 0 → 0 |
| Outcome | 8 / 8 | [49,934](blocks-control/summary.json) → [48,142](blocks/summary.json) | 3.25× → 3.14× | 1.11× → 1.11× | 1.19× → 1.18× | 0.89× → 0.90× | 0 → 0 |
| Outcome | 8 / 1 | [138,069](blocks-control/summary.json) → [129,696](blocks/summary.json) | 4.15× → 3.90× | 1.08× → 1.10× | 1.08× → 1.18× | 0.92× → 0.86× | 15,205 → 15,369 |
| Full trace | 1 / 1 | [53,861](read-blocks-control/summary.json) → [52,099](read-blocks/summary.json) | 3.55× → 3.43× | 1.14× → 1.14× | 1.10× → 1.18× | 0.87× → 0.91× | 0 → 0 |
| Full trace | 8 / 8 | [54,361](read-blocks-control/summary.json) → [52,627](read-blocks/summary.json) | 3.54× → 3.43× | 1.12× → 1.09× | 1.18× → 1.20× | 0.91× → 0.89× | 0 → 0 |
| Full trace | 8 / 1 | [151,753](read-blocks-control/summary.json) → [148,636](read-blocks/summary.json) | 4.55× → 4.37× | 1.12× → 1.07× | 1.23× → 1.11× | 0.84× → 0.92× | 15,387 → 15,467 |
| Outcome repeat | 1 / 1 | [49,423](blocks-control-repeat/summary.json) → [47,619](blocks-repeat/summary.json) | 3.26× → 3.14× | 1.18× → 1.18× | 1.34× → 1.24× | 0.84× → 0.85× | 0 → 0 |
| Outcome repeat | 8 / 8 | [49,970](blocks-control-repeat/summary.json) → [48,138](blocks-repeat/summary.json) | 3.26× → 3.14× | 1.11× → 1.10× | 1.31× → 1.12× | 0.86× → 0.91× | 0 → 0 |
| Outcome repeat | 8 / 1 | [135,288](blocks-control-repeat/summary.json) → [134,543](blocks-repeat/summary.json) | 4.03× → 4.02× | 1.03× → 1.16× | 1.08× → 1.13× | 0.98× → 0.86× | 14,524 → 15,692 |
| Full trace repeat | 1 / 1 | [53,840](read-blocks-control-repeat/summary.json) → [52,095](read-blocks-repeat/summary.json) | 3.55× → 3.44× | 1.17× → 1.17× | 1.19× → 1.19× | 0.82× → 0.87× | 0 → 0 |
| Full trace repeat | 8 / 8 | [54,399](read-blocks-control-repeat/summary.json) → [52,631](read-blocks-repeat/summary.json) | 3.54× → 3.43× | 1.11× → 1.13× | 1.32× → 1.15× | 0.87× → 0.88× | 0 → 0 |
| Full trace repeat | 8 / 1 | [148,827](read-blocks-control-repeat/summary.json) → [146,945](read-blocks-repeat/summary.json) | 4.52× → 4.35× | 1.12× → 1.15× | 1.11× → 1.20× | 0.90× → 0.85× | 14,484 → 15,518 |

At eight independent clients, every candidate trial had a lower allocation ratio than every matching control trial. Outcome p99 improved relative to C# on both passes, but the size varied widely. Full-evidence p99 and throughput changed direction on repeat. These timings do not establish a general speedup.

With eight clients sharing one SKU, SDK bytes per order fell in all four comparisons. **Outcome p99 and throughput worsened relative to C# on both passes.** Paired p99 rose from 1.08× to 1.18× and from 1.08× to 1.13×. Throughput fell from 0.92× to 0.86× and from 0.98× to 0.86×. Retry counts and absolute rates varied substantially, and the full-evidence comparison changed direction. The [shared-SKU follow-up](#shared-sku-latency-and-throughput) tests this observation directly.

## Process tokens and transition events

At eight independent clients, Cohesive allocated **49,956 B/order**, down 2.1% from 51,039. Hand-written Npgsql used 15,339 B/order. The paired allocation ratio fell from **3.33× to 3.26× C#**. With complete process evidence read on every attempt, allocation fell from 55,486 to 54,384 B/order (2.0%). The outcome workload is down 84.3% from the original 317,340 B/order.

**Transition events were the larger cost.** The [baseline EventPipe sample](values/profile/sdk.json.gz) suggested a close comparison at 2,362 B/order in token objects and 2,317 in event objects. Trace lists and arrays added about 839 B/order. The difference between the objects alone was too small to rank reliably by sampling. Direct measurements on one deterministic order put the 17 events 96 bytes ahead of the 26 tokens.

| Per successful placement | [Control](storage-control/objects/summary.json) | [Candidate](storage/objects/summary.json) | Saved |
|---|---:|---:|---:|
| Events including optional records | 2,176 B | 1,320 B | 856 B |
| Token objects at 80 B each | 2,080 B | 1,840 B | 240 B |
| Total for these objects | 4,256 B | 3,160 B | 1,096 B |

[SDK 36f5e1c5](https://github.com/cohesivesystems/cohesive/commit/36f5e1c562c63452cbdbbd3683f27a98dd048946) stores write and routing fields in independent optional records. The debit writes availability and revision. Only those two events need write storage, and none needs routing storage. All six reads, two admissions, two writes, four outcomes and three initializations remain in order. Write and routing events pay for an extra object per populated group. These savings depend on the mix of event kinds.

[SDK 27b3aede](https://github.com/cohesivesystems/cohesive/commit/27b3aede80db0ea16008b4ea8b86c62ebc591ffc) validates output against the source node and publishes the updated bindings and destination together. This removed three intermediate token copies, leaving one original and 22 copies. Advancing consumes a step and resuming a wait keeps the step already consumed.

### Independent checks

The [diagnostic](Storage.cs.in) applies [two hooks](storage.patch) to a disposable SDK export. After two warmups, each of eight verified commits counts original tokens and copies, and measures managed bytes on the executing thread around event construction alone. It sizes tokens separately over 4,096 copies with hooks disabled. The hooks never enter the timed builds. The two object totals exclude container growth, referenced values and binding arrays.

The SHA-256 digest of the complete serialized evidence from the four transition decisions matched across all eight orders per revision. A separate [process check](storage/trace-reads/summary.json) matched the [control](values/trace-reads/summary.json) over 128 deterministic placements per revision, with 4,472 B on first access and zero on repeated access. These checks cover the successful placement fixture.

On unmodified SDK builds, [four synchronous decisions](storage/costs/summary.json) fell from [10,227](values/costs/summary.json) to 9,371 B/order, independently reproducing the 856-byte event reduction. Projection remained at 4,488 B. The [candidate profile](storage/profile/summary.json) sampled about 1,412 B/order in events including nested write records and 1,828 in token objects. Each EventPipe profile used 16,384 placements per arm. Profiling overhead and sampling variation make these estimates unsuitable for measuring end-to-end savings.

### Native Linux comparison

Eight fresh runs checked **221,184 timed placements** across 24 trials. Each cell compares control → candidate. Ratios are medians of 36 paired SDK/C# rounds per scenario per run. Smaller allocation and latency ratios are better. Higher throughput ratios are better. Retry counts are SDK totals across the three trials. The repeat ran the candidate first using the same binaries with new processes and databases.

| Workload | Clients / SKUs | SDK B/order | Allocation | p50 | p99 | Throughput | SDK retries |
|---|---|---:|---:|---:|---:|---:|---:|
| Outcome | 1 / 1 | [50,507](storage-control/summary.json) → [49,408](storage/summary.json) | 3.33× → 3.26× | 1.12× → 1.12× | 1.16× → 1.14× | 0.89× → 0.89× | 0 → 0 |
| Outcome | 8 / 8 | [51,039](storage-control/summary.json) → [49,956](storage/summary.json) | 3.33× → 3.26× | 1.09× → 1.10× | 1.23× → 1.20× | 0.90× → 0.90× | 0 → 0 |
| Outcome | 8 / 1 | [132,624](storage-control/summary.json) → [131,896](storage/summary.json) | 4.06× → 4.10× | 1.04× → 1.17× | 1.12× → 1.13× | 0.89× → 0.88× | 13,596 → 14,174 |
| Full trace | 1 / 1 | [54,937](read-storage-control/summary.json) → [53,850](read-storage/summary.json) | 3.62× → 3.55× | 1.13× → 1.12× | 1.20× → 1.17× | 0.87× → 0.89× | 0 → 0 |
| Full trace | 8 / 8 | [55,486](read-storage-control/summary.json) → [54,384](read-storage/summary.json) | 3.62× → 3.54× | 1.09× → 1.10× | 1.24× → 1.26× | 0.90× → 0.88× | 0 → 0 |
| Full trace | 8 / 1 | [149,491](read-storage-control/summary.json) → [146,187](read-storage/summary.json) | 4.60× → 4.58× | 1.11× → 1.15× | 1.11× → 1.13× | 0.89× → 0.88× | 14,110 → 14,089 |
| Outcome repeat | 1 / 1 | [50,505](storage-control-repeat/summary.json) → [49,400](storage-repeat/summary.json) | 3.33× → 3.26× | 1.17× → 1.16× | 1.14× → 1.23× | 0.84× → 0.85× | 0 → 0 |
| Outcome repeat | 8 / 8 | [51,050](storage-control-repeat/summary.json) → [49,953](storage-repeat/summary.json) | 3.33× → 3.25× | 1.11× → 1.09× | 1.20× → 1.23× | 0.88× → 0.89× | 0 → 0 |
| Outcome repeat | 8 / 1 | [138,447](storage-control-repeat/summary.json) → [132,449](storage-repeat/summary.json) | 4.19× → 4.06× | 1.10× → 1.06× | 1.13× → 1.11× | 0.86× → 0.88× | 14,712 → 14,577 |
| Full trace repeat | 1 / 1 | [54,956](read-storage-control-repeat/summary.json) → [53,844](read-storage-repeat/summary.json) | 3.63× → 3.55× | 1.20× → 1.15× | 1.20× → 1.24× | 0.83× → 0.86× | 0 → 0 |
| Full trace repeat | 8 / 8 | [55,494](read-storage-control-repeat/summary.json) → [54,398](read-storage-repeat/summary.json) | 3.62× → 3.54× | 1.10× → 1.11× | 1.22× → 1.25× | 0.89× → 0.87× | 0 → 0 |
| Full trace repeat | 8 / 1 | [153,440](read-storage-control-repeat/summary.json) → [149,845](read-storage-repeat/summary.json) | 4.64× → 4.54× | 1.08× → 1.14× | 1.17× → 1.12× | 0.89× → 0.91× | 15,105 → 14,799 |

At eight independent clients the allocation saving reproduced in both launch orders. Outcome p50 and p99 changed direction relative to C# on repeat. With full evidence, paired p99 rose by 0.9% and 2.5%, and relative throughput fell by 1.4% and 2.6%. Absolute SDK p99 fell from 2.364 to 2.334 ms and from 2.809 to 2.530 ms, while C# also got faster. A small relative cost with full evidence remains possible. These runs support an allocation improvement only.

With eight clients sharing a SKU, SDK bytes per completed order fell in all four comparisons. Retry counts varied and the outcome allocation ratio to C# moved in opposite directions across the two passes.

## Portable values

At eight independent clients, allocation for the outcome-only workload fell from **52,512 to 51,017 B/order** (2.8%). With full trace access on every attempt, allocation fell from **56,923 to 55,383 B/order** (2.7%). Across the series, outcome allocation fell 83.9% from 317,340 B/order (20.84× C#) to 3.33×. Hand-written Npgsql used 15,334 B/order, leaving 35.7 KB/order.

The [baseline profile](engine/profile/sdk.json.gz) sampled about 3,742 B/order in `Cohesive.Execution.PortableValue`, summed by exact allocation type across all frames. The top factory frame serves many callers. To identify which ones needed a wrapper, we counted successful constructor calls during a single deterministic order, checking each call stack across eight repetitions on macOS arm64 with .NET 10.0.13.

**Parameter checks were the largest source of temporary wrappers.** Four checks occurred in debit expressions and nine in object initializers. The evaluator had already projected the observation. The transition engine wrapped it, validated it and discarded the wrapper. [SDK dbad8f9e](https://github.com/cohesivesystems/cohesive/commit/dbad8f9e80f1be539f2dd1d417b676fffaeb6739) validates concrete parameters, let bindings and match inputs through the same root, contract, constraint, graph and observation checks. Non-concrete states keep their original diagnostics. Retained typed outputs still use portable values.

The debit also reads availability and revision multiple times. [SDK 9d041185](https://github.com/cohesivesystems/cohesive/commit/9d04118504f53889427b64fa51f5266899f235a9) reuses the first original value already recorded for each exact access in one decision. Each occurrence still enters the trace. Candidate writes and fresh commit checks use separate state.

### Allocation attribution

The [counter](Values.cs.in) applies a [constructor hook](values.patch) only to a disposable diagnostic export. Two warmups precede eight checked commits on an isolated PostgreSQL server. The hook groups the first five SDK frames and counts calls, so attribution can depend on JIT inlining. Each run reproduced the same call stacks across its eight orders. With the hook disabled, a separate thread allocation counter measured 4,096 wrappers using an existing contract and observation. Timing runs and EventPipe profiles use the unmodified published commits.

| Per successful order | [Control](value-control/constructors/summary.json) | [Direct validation](validation/constructors/summary.json) | [Both changes](values/constructors/summary.json) |
|---|---:|---:|---:|
| Parameter wrappers | 13 | 0 | 0 |
| Frame read wrappers | 6 | 6 | 2 |
| Other wrappers | 26 | 26 | 26 |
| Total wrappers | 45 | 32 | 28 |
| Wrapper bytes at 80 B each | 3,600 | 2,560 | 2,240 |
| Four transition decisions, bytes | [11,683](engine/costs/summary.json) | [10,642](validation/costs/summary.json) | [10,227](values/costs/summary.json) |

The [decision counter](Costs.cs.in) repeats each transition 16,384 times outside the database. It measured a **12.5% reduction** across all four decisions. The 17 removed wrappers account for 1,360 of approximately 1,456 B/order saved. The remaining 96 bytes are consistent with skipping four frame resolutions. EventPipe attributed about 143 B/order to compiler-generated closure objects in `TryResolveFrame` before reuse and 46 after. Sampling cannot establish the exact size of this contribution. Projection stayed at 4,488 bytes. The [candidate profile](values/profile/sdk.json.gz) sampled 2,465 B/order in this type. Both EventPipe profiles sampled 16,384 verified orders per arm at eight independent clients. Sampling estimates and synchronous constructor counts are independent and should not be added.

The [candidate](values/trace-reads/summary.json) and [control](engine/trace-reads/summary.json) reproduced the same SHA-256 digest of complete process decision evidence over 128 deterministic placements per revision. First access still allocated 4,472 bytes and repeated access allocated zero.

### Native results

Nine Linux runs checked **248,832 timed placements** in 27 trials. Each ratio is the median of 36 within-round SDK/C# pairs per scenario and run. Lower allocation and latency are better. Higher throughput is better.

**Order outcome.** [Control](value-control/summary.json) → [direct validation](validation/summary.json) → [both changes](values/summary.json).

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.42× → 3.36× → 3.33× | 1.17× → 1.18× → 1.12× | 1.27× → 1.19× → 1.12× | 0.86× → 0.84× → 0.90× |
| 8 / 8 | 3.42× → 3.35× → 3.33× | 1.12× → 1.10× → 1.13× | 1.20× → 1.25× → 1.16× | 0.87× → 0.88× → 0.89× |
| 8 / 1 | 4.24× → 4.25× → 4.28× | 1.15× → 1.26× → 1.15× | 1.14× → 1.18× → 1.14× | 0.86× → 0.84× → 0.88× |

Combined medians, SDK / C#, with totals for stale retries.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 50,512 / 15,164 | 932 / 1,052 | 0.92 / 0.81 | 2.43 / 2.11 | 0 / 0 |
| 8 / 8 | 51,017 / 15,334 | 4,432 / 5,101 | 1.68 / 1.46 | 2.83 / 2.31 | 0 / 0 |
| 8 / 1 | 141,667 / 32,895 | 474 / 460 | 1.97 / 2.12 | 235.77 / 225.71 | 15,246 / 15,261 |

**Full evidence.** [Control](read-value-control/summary.json) → [both changes](read-values/summary.json), accessing `Decision.Evidence` on every attempt including stale retries.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.72× → 3.62× | 1.17× → 1.16× | 1.16× → 1.20× | 0.86× → 0.86× |
| 8 / 8 | 3.71× → 3.62× | 1.08× → 1.14× | 1.15× → 1.20× | 0.91× → 0.86× |
| 8 / 1 | 4.77× → 4.61× | 1.18× → 1.08× | 1.18× → 1.06× | 0.84× → 0.90× |

### Reverse-order checks

The outcome and full-evidence controls ran first, followed by direct validation alone and both combined workloads. We repeated each workload with both changes first and the control second. Repeats used the original binaries in fresh processes and databases. Both tables still show control → combined.

**Outcome repeat.** [Control](value-control-repeat/summary.json) → [both changes](values-repeat/summary.json). The eight-client independent comparison fell from 52,382 to 50,704 B/order.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.43× → 3.33× | 1.14× → 1.25× | 1.21× → 1.16× | 0.87× → 0.83× |
| 8 / 8 | 3.42× → 3.32× | 1.11× → 1.12× | 1.25× → 1.19× | 0.87× → 0.88× |
| 8 / 1 | 4.30× → 4.21× | 1.14× → 1.23× | 1.22× → 1.23× | 0.85× → 0.83× |

**Full evidence repeat.** [Control](read-value-control-repeat/summary.json) → [both changes](read-values-repeat/summary.json). The eight-client independent comparison fell from 56,944 to 55,434 B/order.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.72× → 3.62× | 1.14× → 1.21× | 1.26× → 1.20× | 0.86× → 0.81× |
| 8 / 8 | 3.71× → 3.62× | 1.11× → 1.13× | 1.20× → 1.20× | 0.88× → 0.87× |
| 8 / 1 | 4.72× → 4.67× | 1.14× → 1.14× | 1.17× → 1.18× | 0.86× → 0.88× |

The allocation savings reproduced. At eight independent clients, outcome p99 improved relative to C# in both comparisons (1.20× → 1.16× and 1.25× → 1.19×). Outcome p50 rose slightly in both. With every trace accessed, p50 rose (1.08× → 1.14× and 1.11× → 1.13×) and throughput fell (0.91× → 0.86× and 0.88× → 0.87×). Full-trace p99 rose on the first pass and was flat to two decimals on the repeat. Absolute rates varied substantially between launches. These trials leave a possible full-trace timing cost unresolved.

**Contended inventory.** With eight clients sharing one SKU, the first outcome run went from 137,901 to 141,667 SDK bytes per completed order as stale retries rose from 14,320 to 15,246. In reverse order, allocation fell from 146,580 to 144,339 B/order with 15,808 and 16,152 retries respectively. Dividing total SDK allocation by total attempts (4,608 completions plus stale retries per run) gives 33,919 → 32,914 and 33,222 → 32,551 bytes/attempt. This is a descriptive average across successful and rejected attempts. Only successful orders pay for final readback. Retry mix varies, so the independent-client savings do not guarantee lower allocation per completed order under contention.

## Transition engine initialization

[Direct resolution](https://github.com/cohesivesystems/cohesive/commit/c4dc42cada0a97e4da046476ff6db96a9d79ff54) lets each transition engine serve as its own synchronous expression context. This removes a context object and three delegates per decision. A nested item still shadows only the current item. Other interpreters use a callback adapter. [Lazy collections](https://github.com/cohesivesystems/cohesive/commit/62ac614590c3362c19cdc90cdac9dd876191618e) avoid initializing candidate values, read tracking, patch lists, emissions and machine work until the selected path needs them. For example, the three creations return without any of those collections. The debit reads and updates inventory. Each read stays in the trace, while one ordered map keeps the first value per access for conflict checks. A no-op patch remains in the candidate and trace. Only changed patches enter the commit list.

### Allocation attribution

Separate EventPipe profiles sampled 16,384 checked placements per arm at eight independent clients. The [control](normalized/profile/summary.json) attributed about **2,927 B/order** to the transition engine constructor, including 943 for dictionaries, 676 for lists, 885 for delegates and 423 for evaluation contexts. The [candidate](engine/profile/summary.json) attributed about **351 B/order** there. These estimates use the nearest recognized frame. They exclude work moved to first use, so the constructor difference alone would overstate the savings. Earlier summaries now include the same breakdown from their original raw samples.

The [isolated counter](Costs.cs.in) checks typed results and versions, then repeats each decision 16,384 times on macOS arm64 with .NET 10.0.13. It includes first use. Direct resolution saved about 1,216 B/order, followed by 1,233 B/order from the collection changes. Combined decision allocation fell **17.3%**. Projection stayed at 4,488 B/order.

| Decision bytes | [Control](normalized/costs/counters.json) | [Direct resolution](resolver/costs/counters.json) | [Both changes](engine/costs/counters.json) |
|---|---:|---:|---:|
| Debit | 6,097 | 5,794 | 5,545 |
| Submit | 2,705 | 2,401 | 2,073 |
| Hold | 2,625 | 2,321 | 1,993 |
| Enqueue | 2,705 | 2,401 | 2,073 |
| Total before rounding | 14,132 | 12,916 | 11,683 |

The [evidence counter](engine/trace-reads/summary.json) matched the [control digest](normalized/trace-reads/summary.json) of the complete serialized process decision for 128 deterministic placements per revision. First access allocated 4,472 bytes, repeated access zero. This counter is separate from timed trials.

### Native results

Nine Linux runs checked **248,832 timed placements** in 27 trials. Both controls used the previous study's binaries in fresh processes and databases. Each cell gives the median within-round SDK/C# ratio over 36 pairs per scenario and run. Lower allocation and latency are better. Higher throughput is better.

**Order outcome.** [Control](engine-control/summary.json) → [direct resolution](resolver/summary.json) → [both changes](engine/summary.json).

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.59× → 3.51× → 3.43× | 1.12× → 1.11× → 1.15× | 1.19× → 1.20× → 1.12× | 0.89× → 0.88× → 0.87× |
| 8 / 8 | 3.58× → 3.50× → 3.42× | 1.09× → 1.10× → 1.16× | 1.23× → 1.15× → 1.22× | 0.90× → 0.89× → 0.86× |
| 8 / 1 | 4.36× → 4.35× → 4.32× | 1.08× → 1.13× → 1.13× | 1.12× → 1.09× → 1.16× | 0.88× → 0.93× → 0.86× |

Combined medians, SDK / C#, with totals for stale retries.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 51,960 / 15,168 | 982 / 1,084 | 0.87 / 0.77 | 2.33 / 2.03 | 0 / 0 |
| 8 / 8 | 52,447 / 15,321 | 4,162 / 4,879 | 1.74 / 1.48 | 3.17 / 2.62 | 0 / 0 |
| 8 / 1 | 144,584 / 32,818 | 425 / 536 | 2.24 / 1.82 | 225.90 / 205.70 | 15,586 / 15,121 |

**Full evidence.** [Control](read-engine-control/summary.json) → [both changes](read-engine/summary.json), forcing `Decision.Evidence` on every attempt, including stale retries.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.88× → 3.72× | 1.16× → 1.16× | 1.23× → 1.15× | 0.86× → 0.87× |
| 8 / 8 | 3.87× → 3.71× | 1.11× → 1.10× | 1.18× → 1.28× | 0.89× → 0.88× |
| 8 / 1 | 4.89× → 4.68× | 1.16× → 1.12× | 1.14× → 1.14× | 0.88× → 0.89× |

### Reverse-order checks

The timing runs started with both controls, then direct resolution, both changes and both changes with trace access. An initial attempt to launch the combined run failed at revision lookup before the build or any measurements. We reran with the verified SHA. The first outcome comparison showed a higher eight-client p50 and lower throughput, while full trace access had a higher p99. We repeated each workload in reverse order, reusing exactly the same binaries and starting fresh databases. Tables still show control → candidate.

**Outcome repeat.** [Control](engine-control-repeat/summary.json) → [both changes](engine-repeat/summary.json). At eight independent clients, allocation fell from 54,990 to 52,494 B/order. The initial p50 and throughput differences did not reproduce. Even the C# median rate varied from 4,879 to 6,052 orders/s across the original and repeated outcome comparisons.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.59× → 3.43× | 1.15× → 1.14× | 1.21× → 1.17× | 0.86× → 0.87× |
| 8 / 8 | 3.59× → 3.42× | 1.11× → 1.10× | 1.23× → 1.21× | 0.89× → 0.90× |
| 8 / 1 | 4.44× → 4.29× | 1.13× → 1.10× | 1.11× → 1.12× | 0.90× → 0.90× |

**Full evidence repeat.** [Control](read-engine-control-repeat/summary.json) → [both changes](read-engine-repeat/summary.json). At eight independent clients, allocation fell from 59,442 to 56,956 B/order. The initial increase in p99 relative to C# reversed. Paired throughput at eight independent clients was slightly lower in both comparisons (0.89× → 0.88×).

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.88× → 3.72× | 1.13× → 1.11× | 1.17× → 1.15× | 0.89× → 0.90× |
| 8 / 8 | 3.88× → 3.71× | 1.08× → 1.10× | 1.25× → 1.23× | 0.89× → 0.88× |
| 8 / 1 | 4.76× → 4.64× | 1.12× → 1.16× | 1.10× → 1.17× | 0.91× → 0.86× |

All six combined trial allocation ratios were below all six controls in each eight-client independent workload. These observations support an allocation reduction. Timing varied across launches. They do not establish a latency improvement, and a small throughput cost remains possible. With eight clients contending on one SKU, retries vary across arms and multiply work per completed order.

## State normalization

[SDK 7b2f657f](https://github.com/cohesivesystems/cohesive/commit/7b2f657f4bce3adb173e68487de184f00cd37531) removes one dictionary rebuild for each of the four transitions. For example, projecting the inventory debit already produces immutable fields with exact ordinal names. State creation used to copy those fields into a new dictionary, then validate them. The SDK now checks the same snapshot against the receiving entity definition and its qualified shape. Names are checked before types and required fields to preserve diagnostic precedence. Mutable inputs are still copied at the observation boundary. Computed fields get a freshly recomputed map. Keeping a view can extend the lifetime of its backing storage.

### Allocation attribution

The [3dad2897 profile](deferred/profile/summary.json) from the preceding study charged **3,019 B/order** to `EntityDefinition.NormalizeStateValues`. Dictionary entry arrays were the largest contributor at **2,368 B/order** (78%). Dictionary objects, bucket arrays and enumerators accounted for about 267, 247 and 136 bytes respectively. The [7b2f657f profile](normalized/profile/summary.json) has no samples at that removed method. Enumerators at `ValidateStateValues` went from 280 to 436 B/order. The name and value checks still traverse the fields separately.

Both EventPipe runs sampled 16,384 verified orders per arm with eight independent clients. Values are estimated allocation traffic attributed to the nearest recognized frame. Replay adds a breakdown of state normalization, validation and snapshot creation to the older summaries using the unchanged raw samples. The timed runs below use fresh launches without profiling.

The [isolated counter](Costs.cs.in) verifies the four outcomes, typed state and versions before measuring 16,384 iterations per transition on macOS arm64 with .NET 10.0.13. It shows that savings came from constructing state from existing fields. The rows overlap and should not be added.

| Bytes for four transitions | [3dad2897](state-control/costs/summary.json) | [7b2f657f](normalized/costs/summary.json) |
|---|---:|---:|
| Projection including construction and creation validation | 8,104 | 4,488 |
| Construction from immutable fields | 4,608 | 1,136 |
| Creation validation only, three new entities | 2,912 | 2,696 |
| Projection from typed objects | 1,248 | 1,248 |
| Decision evaluation | 14,132 | 14,132 |

### Native results

Five Linux launches checked **138,240 timed placements** in 15 trials. Each arrow shows the median paired SDK/C# ratio for control → candidate over 36 paired rounds per launch and scenario. Higher throughput and lower allocation and latency are better. No independent order retried.

**Order outcome.** The [fresh control](state-control/summary.json) used 58,321 B/order at eight independent clients. The [candidate](normalized/summary.json) used 55,022, saving **5.7%**.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.83× → 3.59× | 1.18× → 1.20× | 1.14× → 1.21× | 0.86× → 0.84× |
| 8 / 8 | 3.83× → 3.59× | 1.16× → 1.11× | 1.26× → 1.19× | 0.89× → 0.89× |
| 8 / 1 | 4.65× → 4.48× | 1.13× → 1.16× | 1.21× → 1.14× | 0.83× → 0.88× |

Candidate medians, SDK / C#, with totals for stale retries.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 54,462 / 15,160 | 1,109 / 1,339 | 0.84 / 0.68 | 1.72 / 1.44 | 0 / 0 |
| 8 / 8 | 55,022 / 15,338 | 4,811 / 5,504 | 1.51 / 1.36 | 2.63 / 2.11 | 0 / 0 |
| 8 / 1 | 146,616 / 32,615 | 602 / 700 | 1.60 / 1.46 | 183.33 / 155.54 | 15,031 / 14,989 |

**Full evidence.** The [control](read-state-control/summary.json) and [candidate](read-normalized/summary.json) access `Decision.Evidence` on every attempt, including stale retries. SDK allocation fell **5.9%** at eight independent clients, from 63,143 to 59,443 B/order. Reading every trace still costs more than consuming only the outcome. The [first-access diagnostic](normalized/trace-reads/summary.json) reproduced the [previous digest](deferred/trace-reads/summary.json) for the complete serialized decision evidence across 128 measured placements.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 4.13× → 3.88× | 1.20× → 1.12× | 1.24× → 1.14× | 0.84× → 0.89× |
| 8 / 8 | 4.11× → 3.87× | 1.12× → 1.10× | 1.23× → 1.21× | 0.87× → 0.90× |
| 8 / 1 | 5.04× → 4.77× | 1.15× → 1.09× | 1.13× → 1.11× | 0.88× → 0.88× |


### Control repeat and timing limits

We ran the outcome and full-evidence controls first, followed by the candidate in the same order. After the candidate diagnostics we [repeated the outcome control](state-control-repeat/summary.json) with the original binaries. At eight independent clients the repeat used **58,690 B/order** (3.83× C#). All three candidate trial ratios were below all six control trial ratios.

Timing was mixed. C# throughput at eight independent clients moved from 3,873 to 5,504 to 5,809 orders/s across the first control, candidate and repeat. Paired SDK/C# throughput was 0.89× in all three. The repeat's p50 and p99 ratios were 1.10× and 1.22×, close to the candidate's 1.11× and 1.19×. With one client the candidate's outcome-only p99 was worse than both controls (1.21× versus 1.14× and 1.12×), while the every-read comparison moved in the other direction. The allocation savings reproduced. These runs do not establish a latency improvement.

## Ephemeral trace construction

The [pre-deferral control](trace-control/profile/summary.json) identified process event objects as the largest single allocation site. EventPipe attributed 4,828 B/order to `Engine.AddTrace`, including 4,164 for event records and 664 for backing arrays. Finalizing the trace added another 338 in arrays. A [direct constructor counter](trace-control/trace-costs/summary.json) independently measured **32 × 128 = 4,096 bytes** for the records. Those 32 events include 11 node entries, 10 token advances, six operation completions, four branch selections and one terminal event.

[SDK 3dad2897](https://github.com/cohesivesystems/cohesive/commit/3dad2897f3a3923afc7d1f8239b7fe08e78afe2b) records local events in blocks of four and shares the definition, continuation and activation within each ephemeral decision. Sequence comes from append order. Each entry captures token, node, branch, detail, resolved sources and operation occurrence. Interaction or receipt data causes capture of the full record. The first read of `ProcessActivationDecision.Evidence` expands the ordered records once, releases the blocks and shares the result across readers and copies. No host work is replayed. Ordinary reference interpretation and durable checkpointing still construct events eagerly.

| Selected sampled bytes/order | [2b9da91e](trace-control/profile/summary.json) | [3dad2897](deferred/profile/summary.json) |
|---|---:|---:|
| Process event records | 4,164 | 0 |
| Process event arrays | 1,002 | 0 |
| Compact blocks | 0 | 2,759 |
| Compact trace holder | 0 | 46 |
| Transition event records | 2,186 | 2,205 |

These are sampled weights from separate marked Linux runs of 16,384 checked placements per arm on eight independent SKUs. Zero means no sampled allocations of that type. The candidate's blocks include 1,809 bytes attributed to the inlined append in `AddTrace` and 950 in `EphemeralProcessTrace.Append`. The profile replay adds a by-type view to earlier summaries without changing earlier raw files or measurements. This view overlaps the method totals. The candidate profile was collected while separate SDK tests were running. Timing runs were isolated from tests and profiling.

### Complete evidence and cost of first use

The [read diagnostic](TraceReads.cs.in) uses a [diagnostic store](trace.patch) to capture a real successful decision. It verifies the persisted batch, sequence, six completions, terminal event, repeated object identity and identical serialized evidence on every iteration. Four warmups precede 128 measured placements per revision on macOS arm64 with .NET 10.0.13. Only the synchronous getters fall inside the thread allocation counter. Both revisions returned the same SHA-256 digest of the complete serialized evidence for this deterministic order. SDK tests also compare eager and deferred traces, including multiple blocks, concurrent readers, source attribution and protected receipt handling.

| Median bytes per access | [Control](trace-control/trace-reads/summary.json) | [Candidate](deferred/trace-reads/summary.json) |
|---|---:|---:|
| First evidence read | 0 | 4,472 |
| Repeated evidence read | 0 | 0 |

The [candidate constructor counter](deferred/trace-costs/summary.json) still measures 4,096 bytes for manually reconstructing all records. The saving comes from deferring their construction. The first read also builds the immutable result array and evidence object.

### Native comparisons

All four launches together checked **110,592 timed placements** in 12 Linux trials. Each arrow shows control → candidate using the median of 36 within-round SDK/C# ratios per scenario and launch. Lower allocation and latency are better. Higher throughput is better.

**Original workload.** The [control](trace-control/summary.json) and [candidate](deferred/summary.json) both use the unchanged timed client. The caller consumes the order outcome and committed readback. It does not inspect the trace.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.98× → 3.84× | 1.13× → 1.17× | 1.20× → 1.14× | 0.86× → 0.87× |
| 8 / 8 | 3.97× → 3.83× | 1.10× → 1.09× | 1.23× → 1.26× | 0.89× → 0.90× |
| 8 / 1 | 4.72× → 4.71× | 1.14× → 1.19× | 1.17× → 1.18× | 0.87× → 0.85× |

For eight independent clients, allocation fell from **60,849 to 58,684 B/order**, a saving of **2,165 B/order (3.6%)**. The three candidate trial ratios were 3.825×, 3.827× and 3.829×. No independent order retried. Under contention the SDK retried 15,551 times versus 13,892 for the control, which largely offset the allocation savings per attempt. Independent p99 moved from 1.23× to 1.26×. Trial ratios overlapped. C# throughput also moved from 6,145 to 5,077 orders/s across launches, so we make no latency or throughput improvement claim.

Candidate medians, SDK / C#, with totals for stale retries.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 58,151 / 15,157 | 996 / 1,138 | 0.93 / 0.79 | 2.03 / 1.75 | 0 / 0 |
| 8 / 8 | 58,684 / 15,339 | 4,624 / 5,077 | 1.59 / 1.49 | 2.78 / 2.28 | 0 / 0 |
| 8 / 1 | 153,980 / 32,634 | 511 / 617 | 1.84 / 1.63 | 209.96 / 171.81 | 15,551 / 15,008 |

**Every attempt reads evidence.** A [one-line client change](read-evidence.patch) accesses the public evidence after every returned decision, including retries. This forces full expansion without charging serialization. The [candidate](read-deferred/summary.json) ran before the [control](read-control/summary.json). C# is unchanged. These runs measure the cost of the different access pattern and stay separate from the original allocation trend.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 3.98× → 4.13× | 1.14× → 1.15× | 1.18× → 1.13× | 0.87× → 0.86× |
| 8 / 8 | 3.97× → 4.11× | 1.12× → 1.10× | 1.25× → 1.16× | 0.87× → 0.89× |
| 8 / 1 | 4.91× → 5.05× | 1.15× → 1.05× | 1.09× → 1.13× | 0.87× → 0.89× |

When every decision was inspected, SDK allocation at eight independent clients rose from **60,860 to 63,122 B/order (+3.7%)**. First access allocated 4,472 bytes in the isolated counter. The two candidate launches differed by 4,438 B/order. A simple linear estimate puts the allocation break-even point near **49%** of independent decisions inspected. That estimate comes from the two endpoints. We did not benchmark a mixed workload, and contention can require multiple attempts per order.

## Reusing locked inventory

[SDK 2b9da91e](https://github.com/cohesivesystems/cohesive/commit/2b9da91e0e27e3f8551da1b01cf10145b00d64e4) avoids a second inventory round trip inside the atomic process. The [process](matrix/SdkStore.cs) locks inventory, checks for an existing order and debits inventory when the order is absent. An unrelated miss leaves the first lock intact. Only the same registered entity, tenant and exact identity can reuse the full snapshot. Every transition discards the slot before any potential write, including writes to another table that might fire a trigger. The debit still authorizes the resource, checks the expected revision and writes with the original `xmin`. Retries start fresh. The initial stock read outside the transaction and the final order readback are unchanged.

### Server-side check

We ran [one verified commit per implementation](LockReads.cs.in) on each revision, separately from timing. A disposable PostgreSQL instance loaded `pg_stat_statements` and cleared its counters before each commit. The host client recorded the normalized locking SQL, calls and returned rows, then verified the persisted batch. The table shows calls to `SELECT … FOR UPDATE`.

| Revision | SDK stock | SDK orders | C# stock | C# orders |
|---|---:|---:|---:|---:|
| [b610809f](repository-control/lock-reads/counters.json) | 2 | 1 | 1 | 1 |
| [2b9da91e](locked/lock-reads/counters.json) | 1 | 1 | 1 | 1 |

Each stock query returned one row per call. Both order lookups found no prior order. This check covers a successful first placement. It does not estimate retry frequency or time spent on each statement.

### Native comparison

The [fresh control](repository-control/summary.json) ran before [locked state reuse](locked/summary.json). Each arrow compares their median within-round SDK/C# ratios over 36 pairs per scenario. Lower allocation and latency are better. Higher throughput is better.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 4.04× → 3.98× | 1.22× → 1.14× | 1.23× → 1.17× | 0.81× → 0.89× |
| 8 / 8 | 4.03× → 3.97× | 1.19× → 1.09× | 1.27× → 1.23× | 0.83× → 0.90× |
| 8 / 1 | 5.32× → 4.66× | 1.51× → 1.08× | 1.49× → 1.11× | 0.68× → 0.90× |

The first comparison saved **998 B/order (1.6%)** for independent clients, from 61,855 to 60,857 B/order. There were no retries in either independent scenario. The following medians are Cohesive / C# on the first candidate launch, with totals for stale retries. Ratios above use paired rounds and can differ from ratios of these medians.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 60,304 / 15,163 | 1,277 / 1,478 | 0.73 / 0.63 | 1.47 / 1.27 | 0 / 0 |
| 8 / 8 | 60,857 / 15,336 | 5,438 / 6,022 | 1.36 / 1.28 | 2.35 / 1.92 | 0 / 0 |
| 8 / 1 | 153,294 / 32,626 | 800 / 888 | 1.11 / 1.03 | 138.23 / 124.99 | 13,783 / 14,531 |

### Reverse-order check

We ran [locked state reuse](locked-repeat/summary.json) again before [the control](repository-control-repeat/summary.json). The arrows still show control → candidate. All four launches together cover **110,592 checked placements** in 12 trials.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 4.05× → 3.98× | 1.27× → 1.12× | 1.23× → 1.18× | 0.81× → 0.88× |
| 8 / 8 | 4.03× → 3.97× | 1.19× → 1.10× | 1.23× → 1.27× | 0.83× → 0.89× |
| 8 / 1 | 5.24× → 4.80× | 1.48× → 1.12× | 1.58× → 1.18× | 0.68× → 0.84× |

With eight independent clients, the p50 gap narrowed from 18.8–19.5% to **8.5–9.9%**. The p99 comparison reversed direction, so there is no consistent independent-client tail improvement. With eight clients sharing one SKU, the p99 gap narrowed from **49–58% to 11–18%**. The SDK also retried less under contention. Timing includes retries, and host speed varied across launches.

The independent-client repeat saved 1,006 B/order, from 61,864.69 to 60,858.25. C# used 15,343 B/order. With one shared SKU, SDK retries fell from 16,040 to 13,783 in the first comparison and from 15,910 to 14,529 in the repeat. The median retry count on the SDK p99 order fell from 95 and 94 to 80.5 in both candidate launches. The corresponding C# p99 counts were 83.5 and 79.5 for the controls, then 83.5 and 83 for the candidates. The shared-SKU allocation change includes the cost of those different retry counts.

## PostgreSQL repository commands and asynchronous operations

The earlier [SDK profile](finalization/profile/summary.json) charged 3,721 B/order to Npgsql parameter objects and 2,050 B/order to commands and parameter collections. The same classes account for 2,947 and 2,563 bytes in hand-written C#. These are gross costs in both implementations. The net difference in those samples explains only a small part of the overall gap.

[Reuse commands](https://github.com/cohesivesystems/cohesive/commit/aaac941d77a45944c9ddbf05e49bacdbf871b374). Previously the SDK created each read and row-lock command from scratch, and overlapping writers could reuse only one spare per template. The repository now retains at most 16 idle commands per SQL template. Concurrent callers borrow different commands without waiting. Extra commands and failed executions are discarded. A successful read closes its reader before returning the command. Reuse clears all parameter values, detaches borrowed transactions and connections, resets connector-specific preparation and validates new inputs. Data-source reads keep their configured connection reset policy. Row locks still belong to the original transaction. This trades bounded retained memory for less allocation per call.

[Reuse internal asynchronous state](https://github.com/cohesivesystems/cohesive/commit/b610809fc5a108661bb4791266f988a06d61cdad). Local row locking, subject creation and transition application each have a single awaiting caller. They now use the same pooled async builder as the mapped write path. Callers can still await a public task repeatedly. Snapshot construction and validation are unchanged.

| Sampled bytes per placement | [19d0f0ef](finalization/profile/summary.json) | [aaac941d](commands/profile/summary.json) | [b610809f](repository/profile/summary.json) |
|---|---:|---:|---:|
| Npgsql parameters, SDK / C# | 3,721 / 2,947 | 0 / 3,104 | 0 / 3,259 |
| Npgsql command objects, SDK / C# | 2,050 / 2,563 | 0 / 2,440 | 0 / 2,427 |
| SDK row locking | 859 | 553 | 104 |
| SDK local creation | 1,314 | 1,314 | 644 |
| SDK local application | 280 | 547 | 169 |
| SDK snapshot construction and scalar reads | 1,705 | 1,685 | 1,724 |

Zero means no sampled objects of those types in the warmed interval. First use, failures and excess demand still allocate. In the command-only run, async state-machine boxes accounted for about 1,613 bytes at the three local operations. The final run sampled 293 bytes of pooled state-machine boxes there. Those estimates are noisy. Uninstrumented tests measure the actual change per order.

The [replay](../../../../cohesive_evals/order_placement.py) counts the named provider types regardless of caller, then attributes remaining ticks by nearest recognized repository frame. The command group includes ordinary, data-source and batch command objects and parameter collections. The snapshot group covers scalar reads, snapshot construction and validation at the selected frames. These groups give a separate view of the same EventPipe samples. They cannot be added to the existing full profile totals. Each profile checked 16,384 placements per arm without contention. The control profile is from the earlier run at the same SDK revision. Both new profiles were collected separately after the timed trials.

### Native results on three pinned SDKs

The [fresh control](finalization-repeat/summary.json), [command reuse](commands/summary.json) and [combined revision](repository/summary.json) each used three fresh Linux trials. These added 82,944 checked orders. Arrows compare the three launches in that order. Each value is a median of 36 within-round SDK/C# ratios. Higher throughput is better.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 4.46× → 4.13× → 4.04× | 1.23× → 1.27× → 1.23× | 1.21× → 1.32× → 1.20× | 0.82× → 0.79× → 0.83× |
| 8 / 8 | 4.60× → 4.10× → 4.03× | 1.19× → 1.19× → 1.19× | 1.20× → 1.19× → 1.27× | 0.84× → 0.84× → 0.83× |
| 8 / 1 | 6.00× → 5.32× → 5.25× | 1.57× → 1.39× → 1.46× | 1.42× → 1.38× → 1.44× | 0.72× → 0.77× → 0.73× |

With eight clients on eight SKUs, SDK allocation fell from **70,729** to **62,905** and then **61,848 B/order**. Command reuse saved 7,823 B/order and pooling suspended operations saved a further 1,057 B/order, based on the unrounded medians. The combined reduction was **12.6%**. The parameter and command ticks cover only the selected object types, so their sum need not match the total change.

First combined run, Cohesive / C#. Retries are totals.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 61,315 / 15,164 | 1,185 / 1,399 | 0.81 / 0.68 | 1.65 / 1.33 | 0 / 0 |
| 8 / 8 | 61,848 / 15,339 | 4,502 / 5,439 | 1.66 / 1.38 | 2.67 / 2.20 | 0 / 0 |
| 8 / 1 | 173,856 / 33,152 | 505 / 705 | 2.02 / 1.41 | 223.16 / 160.96 | 15,991 / 15,162 |

Under contention the p99 order incurred a median 95 retries for the SDK and 87 for C#. The one-SKU scenario includes all retry work.

### Reverse-order check

After the profiles we repeated both new revisions in reverse order because the combined eight-client p99 ratio was higher in the first run. The [combined repeat](repository-repeat/summary.json) and [command-only repeat](commands-repeat/summary.json) added another 55,296 checked placements. The full comparison covers 138,240 timed orders.

| Eight independent clients | Command reuse | Combined |
|---|---:|---:|
| First comparison, B/order | 62,905 | 61,848 |
| Repeat, B/order | 62,898 | 61,858 |
| First comparison, SDK p99 / C# p99 (ms) | 2.86 / 2.36 | 2.67 / 2.20 |
| Repeat, SDK p99 / C# p99 (ms) | 2.58 / 2.07 | 2.60 / 2.07 |

For eight independent clients the command-only and combined p99 ratios were 1.19× and 1.27× in the first comparison, then 1.26× and 1.24× in the repeat. Across all 72 paired rounds per revision the median ratios were 1.23× and 1.26×. The direction changed between runs, so a small tail cost remains possible. The allocation reduction repeated. The pooled ratios use the median of the individual within-round ratios across both launches per SDK. The runs were separate, so these data cannot isolate small timing changes from host variability.

## Expression bindings and decision finalization

We ran three pinned SDKs in succession with the same uninstrumented Linux client and PostgreSQL fixture. Each run used three independent trials. No independent-SKU order retried.

| Eight clients, eight SKUs | SDK bytes/order | C# bytes/order | Three trial allocation ratios |
|---|---:|---:|---|
| [Fresh control, 6ac2eea2](interpreter-repeat/summary.json) | 79,852 | 15,347 | 5.206×, 5.187×, 5.206× |
| [Reuse expression bindings, a872f178](bindings/summary.json) | 72,422 | 15,340 | 4.718×, 4.706×, 4.716× |
| [Also simplify finalization, 19d0f0ef](finalization/summary.json) | 70,857 | 15,326 | 4.622×, 4.649×, 4.625× |

[Reusing the expression context](https://github.com/cohesivesystems/cohesive/commit/a872f1788fabb8cab0ebdf1518904a1ce3686d2d) saved **7,430 B/order**. The reducer used to allocate a dictionary, backing arrays, context and resolver delegates for every expression. This affects subject and input evaluation on four transitions, and other expressions such as choice conditions. Each activation or validation pass now owns one context. It validates and loads each set of bindings, applies any partition override, and clears the entries even on failure. Only the index capacity persists for the rest of the pass.

[Finalizing from one token snapshot](https://github.com/cohesivesystems/cohesive/commit/19d0f0efe7fcec26d03d06fbb992e6f91aeadbf4) saved another **1,565 B/order**, bringing the combined saving to **11.3%**. Empty collections and singletons need no sorting. The explicit safe point retains priority, followed by an active wait in token and node order, then the first terminal token in the already sorted snapshot.

| Sampled bytes per order | [Control](interpreter/profile/summary.json) | [Bindings](bindings/profile/summary.json) | [Final](finalization/profile/summary.json) |
|---|---:|---:|---:|
| Transition invocation | 3,078 | 1,203 | 1,262 |
| Separate process expression helper | 3,740 | 546 | 579 |
| Decision finalization including extracted helpers | 2,414 | 2,369 | 573 |

The [replay](../../../../cohesive_evals/order_placement.py) groups allocation ticks by nearest recognized frame and type in `setupBytesByType`. The invocation rows included dictionary entry arrays (657 B/order), a context (306 B) and resolver delegates (462 B) on the control. These types no longer appeared there after binding reuse. The separate expression helper was in the original “other” category. JIT inlining can attribute similar work to multiple callers across samples. Finalization's ordered iterators accounted for 1,041 B/order in the control and 1,210 B after binding reuse. None appeared in the final sample.

These rows are a second view of the same samples, so do not add them to the existing interpreter totals. The control profile comes from the earlier run on the same revision. Both new profiles ran after timing alongside the local SDK tests. Each checked 16,384 independent placements per arm. Sampling estimates guide attribution. The uninstrumented medians above measure end-to-end savings.

Each arrow below compares separate launches in the same order as above. Values are medians of 36 within-round SDK/C# ratios. Higher throughput is better.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 5.07× → 4.58× → 4.46× | 1.24× → 1.23× → 1.20× | 1.27× → 1.19× → 1.30× | 0.80× → 0.81× → 0.83× |
| 8 / 8 | 5.19× → 4.72× → 4.63× | 1.19× → 1.22× → 1.20× | 1.25× → 1.31× → 1.21× | 0.82× → 0.81× → 0.82× |
| 8 / 1 | 6.97× → 6.33× → 6.06× | 1.67× → 1.66× → 1.55× | 1.49× → 1.48× → 1.46× | 0.68× → 0.69× → 0.71× |

Final medians show Cohesive / C#. Retries are totals.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 67,670 / 15,163 | 925 / 1,157 | 0.94 / 0.77 | 2.16 / 1.70 | 0 / 0 |
| 8 / 8 | 70,857 / 15,326 | 4,105 / 4,960 | 1.76 / 1.46 | 2.98 / 2.35 | 0 / 0 |
| 8 / 1 | 196,250 / 32,420 | 431 / 557 | 2.27 / 1.60 | 257.44 / 191.91 | 16,064 / 14,865 |

The nine trials added **82,944 timed orders**. Allocations improved consistently. Absolute times rose for both implementations in the last run. Eight-client independent p99 rose from 2.52 to 2.98 ms for Cohesive and 1.97 to 2.35 ms for C#. The trial ratios overlap. Single-client p99 also worsened relative to C#. These trials do not establish a latency improvement. Under contention the final p99 order incurred a median 95 retries for Cohesive and 83 for C#.

## Process trace events

Of the [25,543 sampled bytes per order](decision/profile/summary.json) attributed to the interpreter outside scheduling, `Engine.AddTrace` was the largest site at 7,157 bytes. All ticks at this site reported `ProcessTraceEvent`. This was also the largest site on the [preceding revision](prepared/profile/summary.json) at 7,840 bytes. [SDK 6ac2eea2](https://github.com/cohesivesystems/cohesive/commit/6ac2eea2e6208f0b26835041032857c37cdaef30) shares an immutable empty record for seven optional interaction fields. Every event is still created eagerly with its sequence, source references and evidence. A supplied field is retained even when invalid for the event kind, so validation can reject it.

| Sampled bytes per order, Linux | [7f5ecf78](decision/profile/summary.json) | [6ac2eea2](interpreter/profile/summary.json) |
|---|---:|---:|
| Interpreter outside scheduling | 25,543 | 21,516 |
| AddTrace | 7,157 | 4,769 |
| ExecuteTransition | 3,337 | 3,078 |
| CompleteDecision | 2,232 | 2,414 |
| ExecuteToken | 1,874 | 1,750 |

The method rows are part of the first row. The summaries group EventPipe ticks by nearest recognized method, combining overloads. The new profile ran separately from timing and overlapped local tests. Sampling varied even at unchanged methods. Use direct counters for attribution.

The [trace diagnostic](TraceCosts.cs.in) captures a successful placement using a [diagnostic copy of the store](trace.patch), verifies all four tables, and reconstructs the 32 observed events from their evaluated arguments. Both revisions returned 11 node entries, 10 token advances, six operation completions, four branch selections and one terminal event. The thread counter covers only the constructors after 1,024 warmups, repeated 16,384 times on macOS arm64 with .NET 10.0.13. No list growth, database operations or expression evaluation enter that counter.

| Constructor bytes | [Control](decision/trace-costs/summary.json) | [Candidate](interpreter/trace-costs/summary.json) |
|---|---:|---:|
| One local event | 208 | 128 |
| All 32 events per placement | 6,656 | 4,096 |
| One synthetic event with emission and fingerprint | 208 | 232 |

The local event reduction accounts for **2,560 bytes per order**, close to the observed native saving of **2,577 bytes (3.1%)**. A populated event costs an extra 24 bytes. Workloads dominated by interaction events may allocate more. The placement workload measures the local case.

### Fresh native comparison

The [fresh 7f5ecf78 control](decision-repeat/summary.json) and [6ac2eea2 candidate](interpreter/summary.json) each ran three independent Linux trials. Arrows compare their median within-round Cohesive/C# ratios across 36 pairs per scenario. The revisions ran in separate launches. Higher throughput is better.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 5.23× → 5.06× | 1.22× → 1.22× | 1.24× → 1.25× | 0.83× → 0.82× |
| 8 / 8 | 5.35× → 5.19× | 1.19× → 1.19× | 1.34× → 1.30× | 0.83× → 0.82× |
| 8 / 1 | 7.21× → 6.89× | 1.61× → 1.61× | 1.48× → 1.46× | 0.69× → 0.69× |

Candidate medians show Cohesive / C#. Retries are totals.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 76,808 / 15,163 | 1,300 / 1,572 | 0.74 / 0.60 | 1.42 / 1.18 | 0 / 0 |
| 8 / 8 | 79,674 / 15,343 | 5,128 / 6,296 | 1.44 / 1.21 | 2.40 / 1.85 | 0 / 0 |
| 8 / 1 | 225,167 / 32,698 | 693 / 989 | 1.49 / 0.93 | 163.46 / 113.15 | 16,008 / 14,480 |

Eight independent clients used 82,251 bytes per SDK order on the control. Trial allocation ratios of 5.357×, 5.362× and 5.344× fell to 5.185×, 5.183× and 5.197×. The remaining difference is about 64 KB per order. The p99 ratios overlap across trials and absolute SDK p99 moved from 2.36 to 2.40 ms. These measurements support an allocation reduction with no clear latency win. On one hot SKU the candidate's p99 order incurred a median 95 retries for Cohesive and 84 for C#.

## Transition decisions

The [fresh control](prepared-repeat/summary.json) on `0fc79ef8` used 89,347 bytes per independent order. The [new run](decision/summary.json) on [7f5ecf78](https://github.com/cohesivesystems/cohesive/commit/7f5ecf78e3d7a43298ef59ffa32bd44a47a0bd7e) used **6,859 fewer bytes per order** (7.7%), leaving about **67 KB** over C#. Trial allocation ratios were 5.831×, 5.842× and 5.824× for the control and 5.391×, 5.397× and 5.404× for the candidate.

[Isolated counters](Costs.cs.in) show that deciding the debit and three creations cost over twice as much as projecting their results into entity states. Each decision now owns a single synchronous expression context. Every expression selects its node, scope and original or candidate state before evaluation. Empty frames can be shared, and a single observed value needs neither sorting nor an index. The interpreter also skips work for absent derived fields and empty patch lists. Evidence, state validation and transaction boundaries are unchanged.

| Bytes for one order's transitions | [Control](prepared/costs/summary.json) | [Candidate](decision/costs/summary.json) |
|---|---:|---:|
| Four decisions | 21,126 | 14,131 |
| Four state projections | 8,104 | 8,104 |
| Construct four states from fields | 4,608 | 4,608 |
| Create four snapshots from typed values | 1,248 | 1,248 |
| Validate the three created states | 2,912 | 2,912 |
| Four full frames and three empty frames | 2,496 | 384 |

The first two rows are consecutive stages. The other rows are independent controls that overlap these stages or exercise an alternative construction path. Do not add them. The diagnostic checks the resulting values and versions, then measures thread allocation for 16,384 synchronous calls per operation and stage after 1,024 warmups on macOS arm64, .NET 10.0.13. Inputs are prepared outside the counter. The [Linux profile](decision/profile/summary.json) independently estimated 17,982 bytes at transition sites, down from [24,068](prepared/profile/summary.json). Sampling assigns each tick to one stack frame, so it covers a different set of allocations from a whole decision. The profile ran after the timing trials alongside local diagnostics and tests.

Each value below compares Cohesive to C# within the same round, summarized by the median across 36 pairs. Arrows compare independent launches of the fresh control and candidate. Higher throughput is better.

| Clients / SKUs | Allocation | p50 | p99 | Throughput |
|---|---:|---:|---:|---:|
| 1 / 1 | 5.70× → 5.23× | 1.29× → 1.28× | 1.26× → 1.34× | 0.77× → 0.77× |
| 8 / 8 | 5.83× → 5.39× | 1.20× → 1.25× | 1.27× → 1.27× | 0.81× → 0.79× |
| 8 / 1 | 7.34× → 7.05× | 1.43× → 1.37× | 1.51× → 1.49× | 0.69× → 0.75× |

Candidate medians show Cohesive / C#. Retries are totals.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 79,363 / 15,170 | 536 / 640 | 1.80 / 1.40 | 4.03 / 2.93 | 0 / 0 |
| 8 / 8 | 82,487 / 15,320 | 3,363 / 4,378 | 2.12 / 1.67 | 3.97 / 2.88 | 0 / 0 |
| 8 / 1 | 232,244 / 33,454 | 246 / 335 | 3.91 / 2.92 | 447.88 / 295.96 | 15,944 / 15,642 |

Timing was mixed. The eight-client independent p50 ratio increased and throughput fell relative to C#. Single-client p99 also rose, with trial ratios spanning 1.26× to 1.74×. C# itself varied substantially between launches (single-client p50 of 0.82 versus 1.40 ms). These runs establish allocation savings. They leave latency changes uncertain. Under contention the p99 order still incurred a median 94 retries for Cohesive and 77 for C#.

## Earlier process interpreter changes

One successful placement makes two point reads and four transitions inside the atomic process. The [original driver](https://github.com/cohesivesystems/cohesive/blob/152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6/src/Cohesive.Processes/Execution/ProcessReferenceInterpreter.Async.cs) retained database results but started the reducer again after each operation. Seven passes reconstructed the completed prefix, including expressions and trace events.

1. [Resume the reducer](https://github.com/cohesivesystems/cohesive/commit/dbf10dece83d2b0ac8ad4a16ae068cfa0c6d696e). Await each host operation once and apply its evidence before the next token runs. Managed allocation fell 60.3%.
2. [Reuse attribution and skip empty scheduling work](https://github.com/cohesivesystems/cohesive/commit/0fc79ef8ce12774da1e832b41707e844ad090442). Execute a lone ready token directly and skip empty fork, join and partition searches. Retain immutable source references as nodes are reached, scoped to the compiled document. Managed allocation fell a further 29.0%.

The second change preserves the post-round checks because one token can start a fork. The plan cache is bounded by node count and lives until the plan is released. Two documents can have the same semantic fingerprint with different source maps. [SDK tests](https://github.com/cohesivesystems/cohesive/blob/0fc79ef8ce12774da1e832b41707e844ad090442/src/Cohesive.Tests/ExecutionKernel/EphemeralProcessExecutorTests.cs) check exact trace sources, failure locations and separation of those documents.

### Earlier native results

Each ratio is the median of 36 within-round Cohesive/C# ratios. Higher throughput and lower costs are better. The uninstrumented client, database checks, isolation level and retry policy are unchanged.

| Clients / SKUs | Allocation, original → resumed → prepared | p50, original → resumed → prepared | p99, original → resumed → prepared | Throughput, original → resumed → prepared |
|---|---:|---:|---:|---:|
| 1 / 1 | 20.77× → 8.08× → 5.69× | 1.58× → 1.31× → 1.29× | 1.35× → 1.32× → 1.23× | 0.66× → 0.76× → 0.77× |
| 8 / 8 | 20.84× → 8.21× → 5.87× | 1.51× → 1.24× → 1.24× | 1.59× → 1.33× → 1.25× | 0.68× → 0.79× → 0.81× |
| 8 / 1 | 21.61× → 11.28× → 7.30× | 1.53× → 1.49× → 1.41× | 1.82× → 1.54× → 1.57× | 0.64× → 0.68× → 0.69× |

[Prepared medians](prepared/summary.json) show **Cohesive / C#**. Dividing the two medians can give a different number from the median paired ratio. Retries are totals.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 86,363 / 15,173 | 495 / 590 | 1.93 / 1.57 | 4.27 / 3.27 | 0 / 0 |
| 8 / 8 | 89,370 / 15,240 | 3,315 / 4,082 | 2.14 / 1.69 | 4.15 / 3.17 | 0 / 0 |
| 8 / 1 | 245,153 / 34,119 | 231 / 329 | 4.02 / 2.80 | 473.99 / 288.04 | 16,248 / 16,069 |

The archive contains the [original](native/summary.json), [resumed](resumed/summary.json), [original repeat](repeat/summary.json), [prepared](prepared/summary.json) and [resumed repeat](resumed-repeat/summary.json), in collection order. Three independent trials per run each used a fresh process and database. The ratios within each run are paired. Launches across revisions are independent.

Eight independent clients allocated 125,636 bytes per SDK order in the fresh resumed control, versus 89,370 after the follow-up. The prepared allocation ratios were 5.902×, 5.849× and 5.854×. The repeat control measured 8.218×, 8.204× and 8.206×.

Latency was mixed. In that same comparison, paired p50 moved from 1.19× to 1.24× and p99 from 1.35× to 1.25×. The C# control also varied across launches. The evidence supports an allocation reduction, with no clear overall latency win from the second change.

With eight clients on one SKU, each stale revision triggers an immediate retry. In the prepared run the order at each batch's p99 took a median **94 retries** for Cohesive and **77** for C#. Each batch contains 128 orders, so nearest-rank p99 is the second slowest observation. Long waits remain under contention.

### Earlier allocation profiles

The [diagnostic patch](profile.patch) marks an independent 16,384-order batch per implementation with eight clients on independent SKUs. Two 128-order warmups precede each marked interval. All placements, table contents and zero retries are checked. Timing runs use the unchanged client without profiling.

The [stack analyzer](../order-details-http/cpu/Stacks/AllocationStacks.cs) selects one recognized frame per EventPipe tick. The [replay](../../../../cohesive_evals/order_placement.py) separates scheduler frames (token dispatch and replacement, fork admission, joins and partitions) from other interpreter frames. Tick weights estimate allocation traffic at those sites. They cannot identify the exact size of an individual object. The prepared profile was collected alongside the local SDK test suite after both timing runs finished.

| Bytes per SDK placement | [Original](native/profile/summary.json) | [Resumed](resumed/profile/summary.json) | [Resumed repeat](resumed/profile-repeat/summary.json) | [Prepared](prepared/profile/summary.json) |
|---|---:|---:|---:|---:|
| Process counter | 323,282 | 125,748 | 126,646 | 90,819 |
| Scheduling, sampled | 68,149 | 17,110 | 17,899 | 124 |
| Source map, sampled | 64,089 | 15,322 | 15,297 | 0 |
| Other interpreter, sampled | 105,890 | 30,463 | 27,414 | 24,527 |
| Transitions, sampled | 25,029 | 25,088 | 24,748 | 24,068 |
| Npgsql, sampled | 11,913 | 9,708 | 10,800 | 11,203 |
| Other sites, sampled | 50,508 | 28,971 | 31,504 | 31,737 |

The two resumed profiles attributed 32–33 KB per order to scheduling and source resolution. The prepared profile sampled 124 bytes in those groups combined. Zero source-map ticks means no observed samples in the warmed interval. First-use resolution still has a cost. All eight profile weights were within 1.4% of the corresponding process counter. The new grouping uses the original profile files without changing their hashes.

The prepared revision left a gap of about 74 KB per uninstrumented order. Transition and interpreter sites each accounted for about 24 KB of sampled SDK traffic.

## What runs

- Except for the revision handoff tested above, each closed-loop worker reads the stock revision, attempts a Read Committed transaction and reads the order after commit. A stale attempt starts again with a fresh stock read. Failure to place within 128 attempts fails the batch.
- The transaction checks stock and order identity, validates quantity and revision, debits inventory and inserts an order, a reservation and an `OrderPlaced` outbox row. The outbox is a mapped entity. The measurement ends before any relay or broker. There is no HTTP layer or independent background traffic.
- [Cohesive](matrix/SdkStore.cs) uses typed repository reads, a bound atomic process and four transitions. [C#](matrix/ConventionalStore.cs) uses explicit Npgsql commands and a transaction. Both use the same tables, pool of up to eight connections, auto-prepare settings and [contract](matrix/Contract.cs). Their SQL and orchestration can differ.
- Before timing, the [fixture](matrix/Fixture.cs) checks missing stock, invalid quantity, insufficient stock, stale revisions, exact replay, conflicting payload, rollback after a final insert collision, a race for the last unit and concurrent duplicate placement. Every batch checks each returned order and independently compares all four tables against the request schedule, including revisions and a second tenant's stock.

## Measurement and replay

The [driver](matrix/Program.cs) runs directly between Linux containers on Docker on macOS, with .NET 10.0.13 and PostgreSQL 17.10. Each trial starts a new process and database. Two warmup rounds precede 12 measured rounds, rotating the scenarios and alternating which implementation runs first. Three trials × 12 rounds × three scenarios × two implementations × 128 placements give **27,648 timed orders** per run, or 2,239,488 across all 81 runs, including the attempt profile and eight scheduling runs. The shared-SKU crossover adds 55,296 timed orders and the gate profiling and handoff experiments add 248,832 more.

Timing includes retries and readback. Throughput divides completed orders by batch wall time. Allocation divides the process-wide managed allocation delta by completed orders, including worker overhead. Setup, request generation, table resets and post-batch assertions are outside timing. The [manifest](blocks/inputs.json) records source, runtime, binary and trial identities. CI replays the archived evidence and checks for inconsistent input or a stale summary. For eight independent clients every resumed trial must use less than half the lowest original allocation ratio. Each later outcome-only candidate trial must beat every trial from the previous SDK revision, including repeats. Timing has no threshold.

Run from the eval repository root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_placement "$probe"
python3.13 -B -m cohesive_evals.order_contention "$probe"
python3.13 -B -m unittest tests.test_order_placement
```

For fresh collection, use Docker and the .NET 10 SDK. Set `COHESIVE_SDK` to a Git checkout containing the pinned commit. Use a new work directory outside the repository. The collector exports the commit, builds the client and writes the trials and summary to `$work/native/results`.

```sh
work=$(mktemp -d)
python3.13 -B -m cohesive_evals.order_placement "$probe" \
  --sdk "$COHESIVE_SDK" --revision 7d32e8c80f7e27fae29fd2baec7ef232bd01deda \
  --work "$work/native"
python3.13 -B -m cohesive_evals.order_placement "$probe" --read-evidence \
  --sdk "$COHESIVE_SDK" --revision 7d32e8c80f7e27fae29fd2baec7ef232bd01deda \
  --work "$work/read"
python3.13 -B -m cohesive_evals.order_contention "$probe" --sdk "$COHESIVE_SDK" --work "$work/direct"
```

The direct comparison exports both pinned SDKs automatically. It changes only the driver in a disposable build and saves all layouts to `$work/direct/results`.

To reproduce the stale profile and all eight scheduling runs, use two fresh directories. The scheduling command builds each client once. It then launches each workload from the same binaries. The uncoordinated control and the coordinated treatment both use the new SDK to isolate the policy.

```sh
python3.13 -B -m cohesive_evals.order_placement "$probe" --stale --sdk "$COHESIVE_SDK" --revision 7d32e8c80f7e27fae29fd2baec7ef232bd01deda --work "$work/stale"
python3.13 -B -m cohesive_evals.order_placement "$probe" --admission --sdk "$COHESIVE_SDK" --revision dd7353f6ff3de08b3944c1f066021fb846f9e6ea --work "$work/admission"
```

For the deferred trace comparison use `27b3aede80db0ea16008b4ea8b86c62ebc591ffc` as control. Run both commands per revision. To reproduce the diagnostics replace `--read-evidence` with `--blocks`, `--trace-reads`, `--storage` or `--profile`, each in a fresh directory. Only `--blocks` and `--storage` modify the diagnostic export. The archive reuses the `storage` and `read-storage` control binaries, profile, trace-read and object counters. The control buffer counter and all eight timing runs are fresh. Use `matrix.capture_trials` to repeat the same builds in reverse order.

For the preceding storage comparison use `27b3aede80db0ea16008b4ea8b86c62ebc591ffc` and `9d04118504f53889427b64fa51f5266899f235a9` as control. Substitute `--storage`, `--costs`, `--profile` or `--trace-reads` for `--read-evidence` with a fresh work directory for each diagnostic. Only `--storage` modifies the exported SDK for this study. We reused the archived `values` and `read-values` binaries for new control trials, along with the existing control profile and decision and trace-read counters. Repeat both workloads by calling `matrix.capture_trials` with the same binaries and new output directories.

For the earlier portable value comparison use `9d04118504f53889427b64fa51f5266899f235a9` and `62ac614590c3362c19cdc90cdac9dd876191618e` as the matching control. Run both commands once per SDK in fresh work directories. For direct validation alone use `dbad8f9e80f1be539f2dd1d417b676fffaeb6739` with the first command. For the diagnostics substitute `--values`, `--costs`, `--profile` or `--trace-reads` for `--read-evidence` in a new directory. Only the two counters for values and transition costs use the intermediate revision. The archived controls reuse the builds of `engine` and `read-engine`. For each repeat call `matrix.capture_trials` with the same binary and a fresh output directory.

For the earlier engine comparison use `7b2f657f4bce3adb173e68487de184f00cd37531` and `62ac614590c3362c19cdc90cdac9dd876191618e`. For the resolver alone, use `c4dc42cada0a97e4da046476ff6db96a9d79ff54` with the first command and the transition counter. To reproduce the separate allocation profile, transition counter and first-access counter, substitute `--profile`, `--costs` or `--trace-reads` for `--read-evidence`. The archived controls reuse the builds of `normalized` and `read-normalized` with fresh trials via `matrix.capture_trials`.

For the earlier state normalization comparison use `3dad2897f3a3923afc7d1f8239b7fe08e78afe2b` and `7b2f657f4bce3adb173e68487de184f00cd37531`. For the outcome repeat reuse the control build and call `matrix.capture_trials` again with a fresh output directory.

For the preceding trace comparison use `2b9da91e0e27e3f8551da1b01cf10145b00d64e4` and `3dad2897f3a3923afc7d1f8239b7fe08e78afe2b`. Use `--trace-costs` in place of `--costs` to reproduce the event constructor counter.

For the earlier locked inventory comparison use `2b9da91e` and replace `--read-evidence` with `--lock-reads` in the second command. Use `b610809fc5a108661bb4791266f988a06d61cdad` for the matching control. The second command runs a single checked commit per arm from the host against a separate PostgreSQL container. Each timing repeat uses the first command with a new work directory.

For the earlier repository comparison, run the timing command and use `--profile` separately on each candidate. Use `aaac941d77a45944c9ddbf05e49bacdbf871b374` for command reuse alone and `19d0f0efe7fcec26d03d06fbb992e6f91aeadbf4` for the fresh control. The first three timing runs were control, commands and combined. Both allocation profiles followed. The two timing repeats ran combined first and commands second. Use a new work directory for every collection.

For the earlier binding-only run use `a872f1788fabb8cab0ebdf1518904a1ce3686d2d`. For its control use `6ac2eea2e6208f0b26835041032857c37cdaef30`. Repeat the commands with a fresh work directory for each revision.

For earlier diagnostics, use the native command with the indicated flag and a separate work directory. The host counters require matching architectures and .NET versions for comparison.

| Earlier diagnostic | Flag | SDK revisions |
|---|---|---|
| Event construction | `--trace-costs` | `7f5ecf78e3d7a43298ef59ffa32bd44a47a0bd7e` and `6ac2eea2e6208f0b26835041032857c37cdaef30` |
| Transition evaluation | `--costs` | `0fc79ef8ce12774da1e832b41707e844ad090442` and `7f5ecf78e3d7a43298ef59ffa32bd44a47a0bd7e` |

The first single-pass revision is `dbf10dece83d2b0ac8ad4a16ae068cfa0c6d696e` and the original baseline is `152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6`. The local work directory retains diagnostic traces. Only aggregate sites and counts are archived from those traces.
