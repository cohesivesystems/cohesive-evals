# Native order placement

With eight clients on independent SKUs, [Cohesive #952](https://github.com/cohesivesystems/cohesive/pull/952) reduced managed allocation from **317,340 to 82,487 bytes per order** across three changes (74.0%). Hand-written Npgsql allocated 15,320 bytes in the latest run. The paired allocation ratio fell from **20.84× to 8.21× to 5.87× to 5.39×**. No independent placement retried.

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

- Each closed-loop worker reads the stock revision, attempts a Read Committed transaction and reads the order after commit. A stale attempt starts again with a fresh stock read. Failure to place within 128 attempts fails the batch.
- The transaction checks stock and order identity, validates quantity and revision, debits inventory and inserts an order, a reservation and an `OrderPlaced` outbox row. The outbox is a mapped entity. The measurement ends before any relay or broker. There is no HTTP layer or independent background traffic.
- [Cohesive](matrix/SdkStore.cs) uses typed repository reads, a bound atomic process and four transitions. [C#](matrix/ConventionalStore.cs) uses explicit Npgsql commands and a transaction. Both use the same tables, pool of up to eight connections, auto-prepare settings and [contract](matrix/Contract.cs). Their SQL and orchestration can differ.
- Before timing, the [fixture](matrix/Fixture.cs) checks missing stock, invalid quantity, insufficient stock, stale revisions, exact replay, conflicting payload, rollback after a final insert collision, a race for the last unit and concurrent duplicate placement. Every batch checks each returned order and independently compares all four tables against the request schedule, including revisions and a second tenant's stock.

## Measurement and replay

The [driver](matrix/Program.cs) runs directly between Linux containers on Docker on macOS, with .NET 10.0.13 and PostgreSQL 17.10. Each trial starts a new process and database. Two warmup rounds precede 12 measured rounds, rotating the scenarios and alternating which implementation runs first. Three trials × 12 rounds × three scenarios × two implementations × 128 placements give **27,648 timed orders** per run, or 193,536 across all seven runs.

Timing includes retries and readback. Throughput divides completed orders by batch wall time. Allocation divides the process-wide managed allocation delta by completed orders, including worker overhead. Setup, request generation, table resets and post-batch assertions are outside timing. The [manifest](decision/inputs.json) records source, runtime, binary and trial identities. CI replays the archived evidence and checks for inconsistent input or a stale summary. For eight independent clients the test requires every resumed trial to use less than half the lowest original allocation ratio, and every prepared trial to improve on both resumed runs. Every decision trial must also beat all six prepared trials on allocation ratio. Timing has no threshold.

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
  --sdk "$COHESIVE_SDK" --revision 7f5ecf78e3d7a43298ef59ffa32bd44a47a0bd7e \
  --work "$work/native"
python3.13 -B -m cohesive_evals.order_placement "$probe" --profile \
  --sdk "$COHESIVE_SDK" --revision 7f5ecf78e3d7a43298ef59ffa32bd44a47a0bd7e \
  --work "$work/profile"
python3.13 -B -m cohesive_evals.order_placement "$probe" --costs \
  --sdk "$COHESIVE_SDK" --revision 7f5ecf78e3d7a43298ef59ffa32bd44a47a0bd7e \
  --work "$work/costs"
```

For the previous revision use `0fc79ef8ce12774da1e832b41707e844ad090442` for all three commands in a fresh directory. The host counters use the local runtime, so compare matching architectures and .NET versions. For earlier timing and profile runs, use `dbf10dece83d2b0ac8ad4a16ae068cfa0c6d696e`. To collect the baseline, substitute `152ffb73f5bcd32c2415a58ea3b31bc95f03d8c6` in the first two commands using a fresh directory. Only aggregate allocation sites and counts are archived. The local work directory retains diagnostic traces.
