# Reusing verified commit receipts while loading durable orders

[Write stall investigation](../stalls/README.md) traced eight reproduced delays to PostgreSQL synchronizing its write-ahead log. The latest alternating comparison retained 13 stalls on the parent and none on the candidate. The clean order median moved from 354 to 299 ms. No SDK or durability setting changed for this comparison.

A clean order took **289 ms** at the median on [SDK 0a0bec7f](https://github.com/cohesivesystems/cohesive/commit/0a0bec7fae55dc0a8be1f3de50ed4a5bca2db81d), down from **337 ms** on [dfb1451d](https://github.com/cohesivesystems/cohesive/commit/dfb1451d38830ae07ffac2b3084b896e5f3567d6) in alternating trials. The largest cost was repeatedly decoding and re-encoding immutable JSON snapshots inside prior commit receipts. The reader now reuses those snapshots when it can prove their bytes are unchanged.

## Alternating comparison

After unusually slow writes in the [initial runs](#initial-comparison-and-allocation-controls), we ran three fresh pairs on the same Mac in an isolated Linux guest with PostgreSQL 17.10. The launch order was parent then candidate, candidate then parent, parent then candidate. Each launch had a fresh database, server GC and no phase probes. [Replay](../alternating/summary.json) checks nonoverlapping measurement windows, the expected order, source and binary pins, service history and identical scenario rotations.

| Scenario | Standalone loads | Whole order | Paired reduction in loads | Paired reduction in whole orders |
| --- | ---: | ---: | ---: | ---: |
| Clean | 97.5 → 71.2 ms | 337.1 → 289.1 ms | 26.5% | 15.3% |
| Applied, reply lost | 110.8 → 79.4 ms | 390.4 → 333.4 ms | 28.2% | 14.4% |
| Absent, retried | 155.3 → 110.3 ms | 526.5 → 447.7 ms | 29.4% | 15.0% |

The times are medians of 36 orders per scenario and revision. Standalone load time sums all load calls in each order. The percentages use the median of nine ratios of corresponding four-order batch medians, so they can differ from ratios of the displayed times. The candidate completed faster in all 27 PostgreSQL batches, both for loads and for whole orders. Batches share a worker within each trial. There are three independent trial pairs.

Clean whole-order trial medians were 340, 336 and 336 ms for the [parent](../alternating/baseline/inputs.json) and 296, 291 and 283 ms for the [candidate](../alternating/candidate/inputs.json). The in-memory control moved from 53.6 to 53.4 ms. PostgreSQL commit time fell from 122.1 to 103.6 ms per clean order, and renewal time moved from 52.0 to 49.6 ms. No measured commit or renewal took more than 26 ms on either revision in this repeat. The earlier stalls did not recur in this repeat. The [subsequent investigation](../stalls/README.md) reproduced stalls on both revisions across different runs.

## What made loading expensive

The parent already reused a full decode when the current canonical bytes were identical. A lease change or new commit changed the aggregate. Even though earlier receipts still held the same snapshots, the reader would deserialize and canonically re-encode those snapshots again.

The [parent profile](summary.json) and [candidate profile](../loads-repeat/summary.json) use the same [call wrapper](../clock.patch), with [parent](loads.patch) and [candidate](loads-repeat.patch) SDK clocks. Each trial measured 12 PostgreSQL orders per scenario under workstation GC. These are **means across all 36 standalone loads per clean order**. The wrapper also includes the transaction ending and connection disposal. Times are inclusive of instrumentation overhead and separate from the uninstrumented medians.

| Load phase | Before ms | After ms | Before MB | After MB |
| --- | ---: | ---: | ---: | ---: |
| Open transaction and read root | 5.07 | 5.05 | 0.31 | 0.31 |
| Fetch pages including provider reads | 16.75 | 16.43 | 13.33 | 13.37 |
| Build page map | 1.18 | 1.42 | 12.89 | 12.93 |
| Verify pages and assemble bytes | 9.40 | 8.88 | 13.55 | 13.55 |
| Match history and prepare smaller JSON on a hit | — | 3.83 | — | 0.87 |
| Decode JSON | 37.90 | 28.75 | 31.07 | 23.26 |
| Check canonical encoding and finish reconstruction | 39.42 | 28.67 | 11.28 | 8.49 |
| Restore reference store | 0.16 | 0.22 | 0.09 | 0.09 |
| Read provider clock | 4.40 | 4.35 | 0.05 | 0.05 |
| Complete load wrapper | 122.46 | 107.21 | 82.68 | 73.04 |

The JSON round trip took **77.3 ms** on the parent, 63% of the load wrapper. It fell to **61.2 ms** including matching on the candidate. Failed attempts to match history are charged to decode. The last canonical check includes reattaching the verified receipts and validating the complete aggregate. Fetch, copy and page integrity checks were similar. Across all 81 store calls including these loads, the same JSON work fell from 140.6 to 117.5 ms.

Of 36 loads the candidate reused 13.67 whole documents and matched 11.42 additional histories on average. The remaining 10.92 used a full decode. The parent reused 13.08 whole documents. Reuse depends on the previous document surviving garbage collection and the order in which instances are accessed.

## What is safe to reuse

The [reader](https://github.com/cohesivesystems/cohesive/blob/0a0bec7fae55dc0a8be1f3de50ed4a5bca2db81d/src/adapters/Cohesive.Adapters.Postgres/PostgresProcessDurableStorePaging.cs) always checks page presence, byte bounds, page hashes, the assembled length and the aggregate fingerprint. It can reuse the immutable receipts of one weakly held, previously verified aggregate when every old receipt matches byte for byte and at most one new receipt has appeared. The new receipt can sort anywhere. The JSON reader checks object boundaries and exact separator positions under the existing nesting limit.

The reader omits the matched objects only from a temporary decoding buffer. The rest must round-trip through the strict serializer exactly. The original [aggregate constructor](https://github.com/cohesivesystems/cohesive/blob/0a0bec7fae55dc0a8be1f3de50ed4a5bca2db81d/src/Cohesive.Storage/Processes/ProcessDurableStoreDocument.cs) validates the full merged history, ordering, uniqueness and instance identity. A changed historical snapshot, multiple insertions, collection or restart takes the full decoding path. SQL, atomic root publication, lease and fencing checks, persisted bytes and returned evidence stay unchanged.

[SDK tests](https://github.com/cohesivesystems/cohesive/blob/0a0bec7fae55dc0a8be1f3de50ed4a5bca2db81d/src/Cohesive.Tests/Postgres/PostgresProcessDurableStoreTests.cs) compare full documents across lease and receipt changes, including a different snapshot under the same identity and revision. They reject noncanonical spacing, malformed JSON, duplicate and unordered receipts even with valid hashes. The PostgreSQL fixture also tests late page and root failures, migration, concurrent initialization and replay after restart.

## Isolating receipt cost

The [SDK microbenchmark](https://github.com/cohesivesystems/cohesive/blob/0a0bec7fae55dc0a8be1f3de50ed4a5bca2db81d/src/Cohesive.Relations.Benchmarks/PostgresCheckpointPagingBenchmarks.cs) alternates two revisions containing the same current checkpoint and retained snapshots. A whole-document hit is impossible. Both methods verify already fetched pages on the candidate SDK. One uses a fresh reader each time and one keeps the same reader. Setup checks the complete reconstructed fingerprint.

| Receipts | Fresh reader | Repeated reader | Fresh allocation | Repeated allocation |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 55 µs | 52 µs | 33.7 KiB | 33.6 KiB |
| 8 | 679 µs | 165 µs | 277.4 KiB | 78.1 KiB |
| 20 | 1,588 µs | 332 µs | 639.7 KiB | 136.7 KiB |

These [short-run means](history.csv) are from BenchmarkDotNet on the Mac, outside the Linux shipping trials. The large timing intervals, especially for cold reads, limit precision. Allocation differences grow with retained history. The zero-receipt control has no history to reuse. A single-invocation dry run could not establish the effect of reuse because garbage collection can release the previous entry. Reproduce with `dotnet run --project src/Cohesive.Relations.Benchmarks -c Release -- --filter '*PostgresCheckpointHistoryBenchmarks*' --job short` on the candidate SDK.

## Initial comparison and allocation controls

The initial comparison uses the [published parent](../persisted/summary.json) and [new candidate](../restored/summary.json) for server-GC timings. Allocation results come from separate workstation-GC [parent](../persisted-allocations/summary.json) and [candidate](../restored-allocations/summary.json) runs. Each cell is a median over 36 orders per provider and scenario on each revision. MB denotes a million cumulative managed bytes in the worker, including measurement overhead. Load time is the sum across standalone calls in one order.

| Scenario | Load time before → after | Whole order before → after | Allocated MB before → after |
| --- | ---: | ---: | ---: |
| Clean | 98.0 → 77.1 ms | 339.4 → 319.6 ms | 214.3 → 202.2 |
| Applied, reply lost | 110.2 → 88.1 ms | 391.1 → 363.6 ms | 247.4 → 233.2 |
| Absent, retried | 154.0 → 122.1 ms | 523.5 → 491.4 ms | 364.2 → 346.0 |

Standalone loads used 80.1 → 72.4 MB on clean orders, 94.3 → 86.0 MB on lost replies and 135.5 → 123.6 MB on retries. Whole-order allocations fell by 5.6%, 5.8% and 5.0%. All workstation-GC counters passed. The server-GC summaries list counter anomalies separately. Every qualifying order remains in the timing analysis.

The timing trials were more variable than the load measurements alone suggest. The clean candidate trial medians were **401, 336 and 292 ms** for the whole order but **77, 80 and 75 ms** for loads. A retry commit in the first trial took 1,955 ms. A lost-reply renewal in the second took 1,348 ms. Clean lease renewals rose from 49.8 to 59.7 ms at the median. The in-memory control also shifted from 53.5 to 50.1 ms. The CPU gate does not bound disk stalls. The wrappers alone cannot identify the cause of a slow write. This prompted the alternating repeat above.

## Recovery and replay

Fourteen new qualifying trials checked **1,008 timed orders** plus warmups and 14 worker restarts after payment. The [recovery contract](../../README.md#correctness-and-restart) checks exact attempts, idempotency keys, reconciliation, three distinct effects, four activation receipts, bound traces, three consumed replies and terminal replay. The service and database survive worker loss. The native tests exercise one active order at a time and do not establish p99 latency or concurrent capacity.

Two attempts exceeded the predeclared physical CPU thresholds and were repeated at the same index. The [parent diagnostic](excluded.json) and [candidate timing](../restored/excluded.json) archives retain the rejected digests and anonymous CPU samples. No qualifying trial was removed for slow writes.

Reproduce the archived results with Python 3.13 at the eval repository root.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
for study in persisted persisted-allocations loads loads-repeat restored restored-allocations alternating; do
  python3 -m cohesive_evals.order_recovery_storage "$probe" "$study"
done
python3 -m unittest tests.test_order_placement -k order_recovery
```

Fresh runs use the [dedicated VM instructions](../README.md#reproduce), both pinned SDK commits and a new external work directory per study. For example, the following collects both revisions in the alternating schedule.

```sh
python3 -m cohesive_evals.order_recovery_storage "$probe" alternating \
  --sdk /path/to/cohesive --work /new/scratch/alternating
```
