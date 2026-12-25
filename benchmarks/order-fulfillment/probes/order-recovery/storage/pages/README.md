# PostgreSQL page persistence in durable shipping

A clean order now takes **339 ms** at the median, down from **399 ms**. The biggest individual saving in the page profile came from changing how PostgreSQL compresses large binary values. Reusing unchanged parts of the receipt history also reduced the bytes sent to PostgreSQL by 54%. Grouping the remaining inserts cut the number of submissions to one per persistence call in this fixture.

## Isolating the cost

A clean order persisted pages 33 times across initialization, lease changes and commits. On the [parent](summary.json), the worker spent 89.26 ms in this method. That includes 7.33 ms looking up existing fingerprints, 0.54 ms building commands and **80.90 ms submitting and awaiting inserts**. Within that wait, PostgreSQL reported 47.08 ms executing inserts and 1.51 ms planning them. The gap also includes driver, network and server work outside the recorded intervals. The [previous profile](../commits/README.md) measured 76.17 ms in page persistence during the 19 commits alone.

The figures below are **means per clean order** over 12 PostgreSQL orders per diagnostic. A submission is one driver call, potentially containing multiple SQL statements. Payload is uncompressed content sent for missing pages. WAL covers only the insert statements. Server execution sits inside client time, so these columns cannot be added.

| Diagnostic | Missing pages | Submissions | Payload MB | Insert execution ms | Insert WAL MB | Page persistence ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Parent, PGLZ](summary.json) | 136.9 | 136.9 | 7.97 | 47.08 | 2.02 | 89.26 |
| [Parent, LZ4 only](../toast/summary.json) | 137.2 | 137.2 | 7.99 | 7.63 | 1.07 | 40.90 |
| [Parent, new boundaries only](../anchors/summary.json) | 88.5 | 88.5 | 3.66 | 20.43 | 0.97 | 44.02 |
| [Candidate, pre-existing table](../existing/summary.json) | 89.6 | 33.0 | 3.73 | 20.59 | 0.98 | 36.87 |
| [Candidate, new table](../pages-repeat/summary.json) | 90.9 | 33.0 | 3.69 | 4.08 | 0.60 | 19.45 |

* **Compression.** Changing only the disposable server's TOAST compression default to LZ4 cut insert execution by 84% with nearly identical payload. This isolates compression policy and its downstream effects, including WAL volume. It does not measure compressor CPU directly. The SDK detects LZ4 support at bootstrap and sets it only on the content column of a newly created page table. Set `PreferLz4PageCompression = false` to inherit server policy, for example when migrating to hosts without LZ4. Existing tables retain their policy. The [existing-table control](provision.patch) creates the default-compression table before normal bootstrap.
* **Page reuse.** With repeated JSON field names, the low bits of the rolling hash often missed the boundary mask. Cutting at the maximum size shifted subsequent pages when a receipt grew. The [boundary control](anchors.patch) uses the high bits and the lowest hash within the eligible window on a miss. The candidate also bounds rescanning for small configured minimum sizes. Average retained fingerprints across calls rose from 70 to 214 with the candidate. More pages were considered, but fewer needed writing.
* **Submission.** A [separate SDK microbenchmark](submissions.csv) kept SQL, payload and transaction rollback identical and varied only grouping. With eight synthetic pages the means were 3.47 ms serial and 1.60 ms grouped. With 20 they were 8.03 and 3.30 ms. The one-page paths were identical in code and measured 0.64 and 0.63 ms. This short Mac run against Docker Desktop had wide intervals. It supports the direction of the grouping change, separate from the Linux order measurements. An earlier four-invocation pilot was too short. The CSV uses 32 invocations per iteration and three measured iterations.

Each diagnostic used workstation GC, a serial worker and [statement sampling](clock.patch) outside each timed order. The [parent](pages.patch) and [candidate](pages-repeat.patch) clocks cover the same method. Replay checks client counts against PostgreSQL calls and rows, including warmups and restarts. The memory control must record no page SQL. The individual interventions overlap and their savings cannot be summed.

## Whole orders

The [parent SDK](https://github.com/cohesivesystems/cohesive/commit/3e3507b816ef3e58b8e6ab84c7a2b41fb89a36d2) and [candidate SDK](https://github.com/cohesivesystems/cohesive/commit/dfb1451d38830ae07ffac2b3084b896e5f3567d6) ran sequentially on the same Mac using the isolated Linux guest and PostgreSQL 17.10. The controls come from the previous [timing](../validated/summary.json) and [allocation](../validated-allocations/summary.json) archives. Candidate [timing](../persisted/summary.json) and [allocation](../persisted-allocations/summary.json) trials used the same driver and fresh databases without page clocks or statement profiling.

| PostgreSQL scenario | Median time before → after | Time saved | Worker MB before → after | Allocation saved |
| --- | ---: | ---: | ---: | ---: |
| Clean | 399.2 → 339.4 ms | 15.0% | 220.8 → 214.3 | 3.0% |
| Payment applied, reply lost | 459.1 → 391.1 ms | 14.8% | 253.0 → 247.4 | 2.2% |
| Payment absent, retried | 624.5 → 523.5 ms | 16.2% | 376.9 → 364.2 | 3.4% |

Each comparison uses three trials and 36 timed orders per provider and scenario on each revision. Server GC supplied all timings, including orders with invalid allocation counters. Separate workstation GC runs supplied cumulative managed bytes per worker order, including measurement overhead. MB is decimal. Clean PostgreSQL trial medians were 402, 397 and 398 ms before and 341, 343 and 336 ms after. The in-memory median moved from 55.6 to 53.5 ms. This serial fixture cannot establish p99 latency or concurrent capacity.

Clean PostgreSQL store time fell from 351 to 292 ms, including a drop from 179 to 123 ms for commits. Loads still consumed 98 ms. The three HTTP requests took about 34 ms on both revisions. Each interval has its own median.

## Atomicity and execution evidence

The [store](https://github.com/cohesivesystems/cohesive/blob/dfb1451d38830ae07ffac2b3084b896e5f3567d6/src/adapters/Cohesive.Adapters.Postgres/PostgresProcessDurableStore.cs) submits at most 16 missing pages per batch in fingerprint order on the same transaction before conditionally publishing the root. All pages, the root and discovery changes commit together. The canonical checkpoint bytes, page validation and manifest format are unchanged. [SDK tests](https://github.com/cohesivesystems/cohesive/blob/dfb1451d38830ae07ffac2b3084b896e5f3567d6/src/Cohesive.Tests/Postgres/PostgresProcessDurableStoreTests.cs) inject a failure in a later batch and at root publication, verify rollback, retry with a fresh store and read earlier manifests.

Eleven new trials checked 792 timed orders plus warmups and 11 worker exits after payment. The [recovery checks](../../README.md#correctness-and-restart) verify the exact HTTP history, idempotency keys, attempts, reconciliation, one effect per service, activation and reply counts, and terminal replay. One compression-only attempt exceeded the physical-host CPU limits. Its [digest and CPU samples](../toast/excluded.json) are retained. The same trial index was repeated.

## Replay

From the eval repository root with Python 3.13, run the following commands.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
for study in validated validated-allocations pages toast anchors pages-repeat existing persisted persisted-allocations; do
  python3 -m cohesive_evals.order_recovery_storage "$probe" "$study"
done
python3 -m unittest tests.test_order_placement -k order_recovery
```

For new trials follow the [VM and collection steps](../README.md#reproduce) with the study name, both SDK pins and a fresh external work directory per study. Run the diagnostic overlays only on disposable, isolated PostgreSQL instances. They load `pg_stat_statements` with planning enabled and reset statistics between orders. For the separate [submission benchmark](https://github.com/cohesivesystems/cohesive/blob/dfb1451d38830ae07ffac2b3084b896e5f3567d6/src/Cohesive.Relations.Benchmarks/PostgresPagePersistenceBenchmarks.cs) set `COHESIVE_POSTGRES_TEST_CONNECTION_STRING` to a disposable PostgreSQL database and run `dotnet run --project src/Cohesive.Relations.Benchmarks -c Release -- --filter '*PostgresPagePersistenceBenchmarks*' --job short` in the SDK checkout.
