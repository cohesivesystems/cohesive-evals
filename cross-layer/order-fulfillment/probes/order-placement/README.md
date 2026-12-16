# Native order placement

How much does a complete placement cost when a customer reserves one SKU and immediately reads back the committed order? On [Cohesive 152ffb73](https://github.com/cohesivesystems/cohesive/commit/152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6), eight independent clients allocated **317 KB per order** with the atomic process and **15 KB** with hand-written Npgsql. Both completed without retries. The allocation gap is already present with one client.

## Results

Each cell shows **Cohesive / C#** medians across 36 batches per implementation. KB uses 1,000 managed bytes. The second table reports medians of within-round ratios, which can differ from dividing the first table's medians.

| Clients / SKUs | Orders/s | p50 ms | p99 ms | KB/order | Total stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 394 / 565 | 2.43 / 1.64 | 4.61 / 3.29 | 315 / 15 | 0 / 0 |
| 8 / 8 | 2,731 / 4,135 | 2.61 / 1.75 | 5.32 / 3.22 | 317 / 15 | 0 / 0 |
| 8 / 1 | 182 / 313 | 5.50 / 3.25 | 597 / 322 | 733 / 34 | 16,356 / 16,249 |

| Clients / SKUs | Throughput | p50 | p99 | Allocation |
|---|---:|---:|---:|---:|
| 1 / 1 | 0.66× | 1.58× | 1.35× | 20.77× |
| 8 / 8 | 0.68× | 1.51× | 1.59× | 20.84× |
| 8 / 1 | 0.64× | 1.53× | 1.82× | 21.61× |

On one shared SKU, each client retries a stale revision immediately. Some clients repeatedly lose the race. The order at each batch's p99 took a median **94.5 retries** for Cohesive and **75** for C#. This is a contention stress case. With just 128 orders per batch, nearest-rank p99 is the second slowest observation. Treat it as a diagnostic of this retry policy.

The [summary](native/summary.json) includes trial-level ratios for latency and allocations. The three independent 8 / 8 allocation ratios are 20.83×, 20.87× and 20.82×. The next step is to profile the uncontended path, separating stock and order reads from process execution, transition evaluation and persistence. These observations do not attribute bytes to individual components.

## What runs

- Each closed-loop worker reads the stock revision, attempts a Read Committed transaction and reads the order after commit. A stale attempt starts again with a fresh stock read. Failure to place within 128 attempts fails the batch.
- The transaction checks stock and order identity, validates quantity and revision, debits inventory and inserts an order, a reservation and an `OrderPlaced` outbox row. The outbox is a mapped entity. The measurement ends before any relay or broker. There is no HTTP layer or independent background traffic.
- [Cohesive](matrix/SdkStore.cs) uses typed repository reads, a bound atomic process and four transitions. [C#](matrix/ConventionalStore.cs) uses explicit Npgsql commands and a transaction. Both use the same tables, pool of up to eight connections, auto-prepare settings and [contract](matrix/Contract.cs). Their SQL and orchestration can differ.
- Before timing, the [fixture](matrix/Fixture.cs) checks missing stock, invalid quantity, insufficient stock, stale revisions, exact replay, conflicting payload, rollback after a final insert collision, a race for the last unit and concurrent duplicate placement. Every batch checks each returned order and independently compares all four tables against the request schedule, including revisions and a second tenant's stock.

## Measurement and replay

The [driver](matrix/Program.cs) runs directly between Linux containers on Docker on macOS, with .NET 10.0.13 and PostgreSQL 17.10. Each trial starts a new process and database. Two warmup rounds precede 12 measured rounds, rotating the scenarios and alternating which implementation runs first. Three trials × 12 rounds × three scenarios × two implementations × 128 placements give **27,648 timed orders**.

Timing includes retries and readback. Throughput divides completed orders by batch wall time. Allocation divides the process-wide managed allocation delta by completed orders, including worker overhead. Setup, request generation, table resets and post-batch assertions are outside timing. The [manifest](native/inputs.json) records source, runtime, binary and trial identities. CI replays the archived evidence and checks for inconsistent input or a stale summary. This initial baseline sets no speed threshold.

Run from the eval repository root with Python 3.13.

```sh
probe=cross-layer/order-fulfillment/probes/order-placement
python3.13 -B -m cohesive_evals.order_placement "$probe"
python3.13 -B -m unittest tests.test_order_placement
```

For fresh collection, use Docker and the .NET 10 SDK. Set `COHESIVE_SDK` to a Git checkout containing the pinned commit. Use a new work directory outside the repository. The collector exports the commit, builds the client and writes the trials and summary to `$work/native/results`.

```sh
work=$(mktemp -d)
python3.13 -B -m cohesive_evals.order_placement "$probe" \
  --sdk "$COHESIVE_SDK" --revision 152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6 \
  --work "$work/native"
```
