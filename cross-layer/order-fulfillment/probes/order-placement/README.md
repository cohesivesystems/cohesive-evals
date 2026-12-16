# Native order placement

With eight independent clients, [Cohesive #952](https://github.com/cohesivesystems/cohesive/pull/952) reduced managed allocation from **317,340 to 125,926 bytes per order** (60.3%). Hand-written Npgsql allocated 15,337 bytes in the candidate run. The median paired allocation ratio fell from **20.84× to 8.21×**. There were zero retries in this comparison.

## What changed

One successful placement makes two point reads and four transitions inside the atomic process. The [original driver](https://github.com/cohesivesystems/cohesive/blob/152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6/src/Cohesive.Processes/Execution/ProcessReferenceInterpreter.Async.cs) restarted the reducer after each host operation. It reused the physical results, but seven passes reconstructed the prefix of the same execution, including trace events, source references, expressions and scheduling decisions.

The [new driver](https://github.com/cohesivesystems/cohesive/blob/dbf10dece83d2b0ac8ad4a16ae068cfa0c6d696e/src/Cohesive.Processes/Execution/ProcessReferenceInterpreter.Async.cs) suspends one private reducer at each call, applies the returned evidence and continues in token order. The synchronous and asynchronous ports share the scheduler. The placement client, isolation level, retry policy and assertions are unchanged.

## Native results

Ratios divide Cohesive by C# within each paired round and take the median over 36 rounds. Higher throughput and lower costs are better. The [original baseline](native/summary.json) and [fresh repeat](repeat/summary.json) use [152ffb73](https://github.com/cohesivesystems/cohesive/commit/152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6). The [candidate](resumed/summary.json) uses [dbf10dec](https://github.com/cohesivesystems/cohesive/commit/dbf10dece83d2b0ac8ad4a16ae068cfa0c6d696e). The collection order was original, candidate, then repeat.

| Clients / SKUs | Original bytes ratio | Repeat bytes ratio | Candidate bytes ratio | Throughput, original → candidate | p50, original → candidate | p99, original → candidate |
|---|---:|---:|---:|---:|---:|---:|
| 1 / 1 | 20.77× | 20.77× | 8.08× | 0.66× → 0.76× | 1.58× → 1.31× | 1.35× → 1.32× |
| 8 / 8 | 20.84× | 20.81× | 8.21× | 0.68× → 0.79× | 1.51× → 1.24× | 1.59× → 1.33× |
| 8 / 1 | 21.61× | 22.13× | 11.28× | 0.64× → 0.68× | 1.53× → 1.49× | 1.82× → 1.54× |

Candidate medians below show **Cohesive / C#**. Dividing these medians can give a different number from the median paired ratio. Retries are totals.

| Clients / SKUs | Bytes/order | Orders/s | p50 ms | p99 ms | Stale retries |
|---|---:|---:|---:|---:|---:|
| 1 / 1 | 122,476 / 15,166 | 747 / 944 | 1.28 / 1.00 | 2.50 / 1.95 | 0 / 0 |
| 8 / 8 | 125,926 / 15,337 | 3,761 / 4,827 | 1.91 / 1.53 | 3.38 / 2.49 | 0 / 0 |
| 8 / 1 | 372,517 / 33,073 | 352 / 512 | 2.75 / 1.91 | 322.93 / 209.67 | 16,018 / 15,182 |

For eight independent clients the candidate's trial allocation ratios were 8.204×, 8.216× and 8.211×. The repeat measured 317,866 SDK bytes per order. Its paired p50 and p99 were 1.45× and 1.64×. Absolute latency varied across processes, including for C#. Only the arms within each run were paired. The results support the allocation reduction more strongly than a precise latency gain.

On one shared SKU, each client immediately retries a stale revision. In the candidate run the order at each batch's p99 took a median **95 retries** for Cohesive and **82** for C#. Each batch contains 128 orders, so nearest-rank p99 is the second slowest observation. Long waits remain under contention.

## Allocation profiles

The [diagnostic patch](profile.patch) marks a separate 16,384-order batch per implementation and revision with eight clients on independent SKUs. Two 128-order warmups precede each marked interval. All placements, table contents and zero retries are checked. The [stack analyzer](../order-details-http/cpu/Stacks/AllocationStacks.cs) assigns each EventPipe tick to one recognized frame. These weights estimate allocation traffic at sampled sites. They are distinct from inclusive call-tree costs and exact object sizes.

| Managed bytes per SDK placement | [Original](native/profile/summary.json) | [Resumed](resumed/profile/summary.json) |
|---|---:|---:|
| Process counter | 323,282 | 125,748 |
| Interpreter sites, sampled | 174,039 | 47,573 |
| Source map sites, sampled | 64,089 | 15,322 |
| Transition sites, sampled | 25,029 | 25,088 |
| Npgsql sites, sampled | 11,913 | 9,708 |
| Other sites, sampled | 50,508 | 28,971 |

Interpreter and source map sites account for about **175 KB of the 198 KB** reduction in the diagnostic counter. Sampled totals were within 1.4% of process counters across the four profiles. A [fresh CLI repeat](resumed/profile-repeat/summary.json) measured 126,646 SDK bytes and 15,938 C# bytes. The uninstrumented runs above determine the headline results. The remaining 111 KB per order above C# warrants a closer look at scheduling and source resolution within the single pass.

## What runs

- Each closed-loop worker reads the stock revision, attempts a Read Committed transaction and reads the order after commit. A stale attempt starts again with a fresh stock read. Failure to place within 128 attempts fails the batch.
- The transaction checks stock and order identity, validates quantity and revision, debits inventory and inserts an order, a reservation and an `OrderPlaced` outbox row. The outbox is a mapped entity. The measurement ends before any relay or broker. There is no HTTP layer or independent background traffic.
- [Cohesive](matrix/SdkStore.cs) uses typed repository reads, a bound atomic process and four transitions. [C#](matrix/ConventionalStore.cs) uses explicit Npgsql commands and a transaction. Both use the same tables, pool of up to eight connections, auto-prepare settings and [contract](matrix/Contract.cs). Their SQL and orchestration can differ.
- Before timing, the [fixture](matrix/Fixture.cs) checks missing stock, invalid quantity, insufficient stock, stale revisions, exact replay, conflicting payload, rollback after a final insert collision, a race for the last unit and concurrent duplicate placement. Every batch checks each returned order and independently compares all four tables against the request schedule, including revisions and a second tenant's stock.

## Measurement and replay

The [driver](matrix/Program.cs) runs directly between Linux containers on Docker on macOS, with .NET 10.0.13 and PostgreSQL 17.10. Each trial starts a new process and database. Two warmup rounds precede 12 measured rounds, rotating the scenarios and alternating which implementation runs first. Three trials × 12 rounds × three scenarios × two implementations × 128 placements give **27,648 timed orders** per run, or 82,944 including both baseline runs and the candidate.

Timing includes retries and readback. Throughput divides completed orders by batch wall time. Allocation divides the process-wide managed allocation delta by completed orders, including worker overhead. Setup, request generation, table resets and post-batch assertions are outside timing. The [manifest](native/inputs.json) records source, runtime, binary and trial identities. CI replays the archived evidence and checks for inconsistent input or a stale summary. The archive test requires every candidate trial to use less than half the lowest baseline allocation ratio in the eight-client, eight-SKU case. Timing has no threshold.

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
  --sdk "$COHESIVE_SDK" --revision dbf10dece83d2b0ac8ad4a16ae068cfa0c6d696e \
  --work "$work/native"
python3.13 -B -m cohesive_evals.order_placement "$probe" --profile \
  --sdk "$COHESIVE_SDK" --revision dbf10dece83d2b0ac8ad4a16ae068cfa0c6d696e \
  --work "$work/profile"
```

To collect the baseline, substitute `152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6` in both commands using a fresh directory. Only aggregate allocation sites and counts are archived. The local work directory retains diagnostic traces.
