# PostgreSQL checkpoint costs in durable shipping

[Write stall investigation](stalls/README.md) traced eight reproduced delays to PostgreSQL synchronizing its write-ahead log. The latest alternating comparison retained 13 stalls on the parent and none on the candidate. The clean order median moved from 354 to 299 ms. No SDK or durability setting changed for this comparison.

[Checkpoint reconstruction](loads/README.md) reduced median clean orders from **337 to 289 ms** in alternating trials. The initial comparison measured **339 to 320 ms** with intermittent write stalls. Separate worker allocation controls measured **214 to 202 MB**.

[PostgreSQL page persistence](pages/README.md) lowered the clean order median from **399 to 339 ms** and worker allocations from **221 to 214 MB**. The comparison includes fresh and pre-existing page table diagnostics.

[Envelope validation](commits/README.md) reduced the clean PostgreSQL median again, from **726 to 399 ms**, and worker allocations from **541 to 221 MB**. The results below describe the earlier checkpoint study.

[SDK #1205](https://github.com/cohesivesystems/cohesive/pull/1205) reduced the median clean order from **940 to 726 ms**. The largest change was in the 36 loads, from 216 to 104 ms combined. The worker still made 81 store calls and three HTTP requests. The median time in the 19 commits moved from 359 to 348 ms.

## End-to-end results

Compare [parent d4326b0c](https://github.com/cohesivesystems/cohesive/commit/d4326b0c133d44dc364cf9e563159273e75aa376) with [candidate c5e8617f](https://github.com/cohesivesystems/cohesive/commit/c5e8617f63394a596330fa1424b10189ba6e8f25). Each column gives a median of 36 timed orders per scenario and store, pooled over three fresh server-GC trials per revision. Neither build includes the phase probes. Percentages use the unrounded medians in [before](before/summary.json) and [after](after/summary.json).

| Payment outcome | PostgreSQL before | PostgreSQL after | Reduction | Store time before → after | Memory control before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 940 ms | 726 ms | 22.7% | 745 → 533 ms | 327 → 334 ms |
| Applied, reply lost | 1,073 ms | 814 ms | 24.1% | 844 → 594 ms | 370 → 382 ms |
| Absent, retried | 1,436 ms | 1,055 ms | 26.5% | 1,159 → 786 ms | 444 → 458 ms |

Revisions ran sequentially. The three clean PostgreSQL trial medians were 947, 936 and 933 ms before, then 764, 726 and 703 ms after. Trial variation limits precision. Both providers used the [same serial worker](../matrix/Worker.cs) with separate HTTP and database processes. The in-memory reference isolates provider overhead. It lacks crash recovery. This fixture measures one active order at a time. Concurrent capacity, tail latency and cache hit rates across unrelated orders remain unmeasured.

## Where the time went

One [instrumented parent trial](phases/summary.json) measured 12 timed orders per scenario and store under workstation GC. The [SDK instrumentation](storage.patch) and [wrapper](clock.patch) separate intervals within each call. The averages here add up across calls and include instrumentation overhead. Keep them separate from the server-GC medians.

| Clean PostgreSQL order | Mean ms | Mean MB allocated |
| --- | ---: | ---: |
| Reference store operation | 227.3 | 159.6 |
| JSON decode | 139.7 | 96.9 |
| Canonical re-encoding to check the loaded document | 131.5 | 35.0 |
| Outgoing canonical encoding | 133.8 | 36.5 |
| Split and hash replacement pages | 44.1 | 61.7 |
| Write missing pages | 98.8 | 8.6 |
| Fetch pages | 49.1 | 30.4 |
| Verify and assemble pages | 19.8 | 30.0 |

The reference operation was the largest single interval. Repeated JSON work was the largest avoidable group. **48 of 81 calls** prepared pages without publishing a root. Their outgoing encoding and paging cost 106 ms. On 47 subsequent reads of the unchanged state, decoding and canonical verification cost another 157 ms. These timings describe potential savings before the change. A later GC or another instance using the store can evict the shared decode.

The adapter checks the retained storage revision after the reference operation. A match skips replacement paging only when the root's terminal flag also agrees. Each call still verifies current page bounds, hashes and aggregate fingerprint. A weak reference can supply the last immutable canonical decode after exact byte equality. Changes and discovery flag repairs still use root compare-and-swap. The schema, evidence, provider clock, worker fencing and transaction boundaries are unchanged.

A separate [BenchmarkDotNet short run](paging.csv) on macOS Arm64 with .NET 10.0.13 measured a collection checkpoint with pages already fetched. Repeated verification averaged 29.15 µs and 38.80 KiB versus 902.50 µs and 257.47 KiB for a modeled cold decode and replacement. This local microbenchmark excludes network and SQL and uses separate host conditions. Run it on the candidate with `dotnet run --project src/Cohesive.Relations.Benchmarks -c Release -- --filter '*PostgresCheckpointPagingBenchmarks*' --job short`.

## Allocations and verification

| PostgreSQL scenario | Before | After | Reduction | Inside store before → after |
| --- | ---: | ---: | ---: | ---: |
| Clean | 629 MB | 541 MB | 14.0% | 490 → 402 MB |
| Applied, reply lost | 708 MB | 604 MB | 14.7% | 552 → 450 MB |
| Absent, retried | 942 MB | 791 MB | 16.0% | 757 → 609 MB |

The server-GC allocation checks detected inconsistent counters on both revisions. All server-GC orders remain in the timing results. The separate [parent](allocation-baseline/summary.json) and [candidate](allocations/summary.json) controls apply the same [workstation GC patch](../workstation.patch) and require valid counters throughout. MB denotes one million cumulative managed bytes in the worker per order, including measurement overhead.

Across 12 uninstrumented trials and one diagnostic trial, the fixture checked 936 timed orders plus warmups and 13 worker exits after payment. On restart a fresh process reconciled the existing payment and finished shipping. Replay checks the exact attempt sequence, reconciliation, three effects per order, terminal replay, persisted identity and complete trial rotation. See the [fixture protocol](../README.md) for the lease timing, failure injection and isolation settings.

Four attempts exceeded the original quiet-host limits. The archive retains CPU samples and hashes for [one diagnostic](phases/excluded.json), [one timing baseline](before/excluded.json) and [two allocation controls](allocation-baseline/excluded.json). Each index was repeated. No qualifying order was removed for latency.

## Reproduce

Use Python 3.13 from the eval repository root. Each study verifies source hashes, published SDK pin, driver and trial hashes, CPU coverage and service history. The phase replay also checks interval order and accounting against each enclosing call.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
for study in phases before after allocation-baseline allocations; do
  python3 -m cohesive_evals.order_recovery_storage "$probe" "$study"
done
python3 -m unittest tests.test_order_placement -k order_recovery
```

For new runs, use the [dedicated VM setup](../../order-placement/README.md) and a checkout containing both SDK commits. Set `DOCKER_HOST` and `COHESIVE_BENCH_VM_PID` for the guest. Supply a fresh external directory per study.

```sh
python3 -m cohesive_evals.order_recovery_storage "$probe" after \
  --sdk /path/to/cohesive --work /new/scratch/after
```
