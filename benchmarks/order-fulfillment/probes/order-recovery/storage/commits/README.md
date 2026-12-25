# Durable shipping after envelope validation changes

The [SDK change](https://github.com/cohesivesystems/cohesive/commit/3e3507b816ef3e58b8e6ab84c7a2b41fb89a36d2) reduced the median PostgreSQL order from **726 to 399 ms**. It reuses the serializer's strict wire metadata across calls. Every validation still serializes and fingerprints the complete current envelope. The fingerprint-only API uses the existing canonical digest writer, which avoids allocating a returned copy of the canonical bytes. No request, digest or validation result is cached.

## Where the cost was

During a commit the reference store validates previously emitted envelopes and durable operation requests against proposed replacements. It fingerprints both sides for every retained entry. The former implementation built fresh serializer metadata for each call. That cost affected both PostgreSQL and the in-memory reference store.

One timed diagnostic trial per revision used the same [commit clocks](storage.patch) and [store wrapper](clock.patch). The [parent profile](summary.json) and [candidate repeat](../commit-repeat/summary.json) each cover 12 timed orders per provider and scenario under workstation GC. These are additive means across 19 commits per clean PostgreSQL order. The intervals include measurement overhead.

| Phase | Before ms | After ms | Before MB | After MB |
| --- | ---: | ---: | ---: | ---: |
| Check emitted envelopes | 103.99 | 0.87 | 79.89 | 0.17 |
| Check durable operation history | 92.99 | 0.83 | 78.77 | 0.17 |
| Build receipt and updated state | 0.045 | 0.040 | 0.016 | 0.016 |
| Open transaction, read and reconstruct | 70.22 | 63.53 | 48.23 | 43.24 |
| Prepare replacement pages | 42.43 | 44.99 | 25.03 | 24.83 |
| Persist missing pages | 70.49 | 76.17 | 7.75 | 8.01 |
| Write root | 3.11 | 3.37 | 0.10 | 0.10 |

Emissions and durable operation validation together accounted for **197 ms and 159 MB** before, then **1.7 ms and 0.34 MB**. Committing a new receipt was inexpensive. Page persistence is now the largest measured commit interval. It includes finding existing pages and submitting missing pages. A single diagnostic per revision cannot establish a change in database performance.

### Isolating metadata setup

The [BenchmarkDotNet short run](fingerprint.csv) used .NET 10.0.13 on the Arm64 Mac. The [benchmark](https://github.com/cohesivesystems/cohesive/blob/3e3507b816ef3e58b8e6ab84c7a2b41fb89a36d2/src/Cohesive.Relations.Benchmarks/InteractionFingerprintBenchmarks.cs) first checks that all three methods return the same versioned digest. The first two methods both allocate the canonical bytes. Their difference isolates metadata reuse. The last column measures the public fingerprint-only method after warmup. Each cell reports mean allocated KiB per request fingerprint.

| Request payload | Fresh metadata | Shared metadata | Shared metadata and direct digest |
| --- | ---: | ---: | ---: |
| Flat | 1,072.88 | 3.71 | 2.16 |
| Nested | 1,073.41 | 4.28 | 2.16 |
| Collection of 128 | 1,092.66 | 21.02 | 2.16 |
| Collection of 4,096 | 1,649.77 | 561.05 | 2.18 |

These local samples isolate allocation sources. The short timing intervals were noisy, particularly with fresh metadata. The large payload still costs CPU proportional to the content. Reproduce from the SDK checkout with `dotnet run --project src/Cohesive.Relations.Benchmarks -c Release -- --filter '*InteractionFingerprintBenchmarks*' --job short`.

## End-to-end measurements

The [unmodified shipping driver](../../matrix/Worker.cs) ran in a dedicated Linux guest with PostgreSQL 17.10 and separate service and worker processes. The parent is the [previously published SDK c5e8617f](https://github.com/cohesivesystems/cohesive/commit/c5e8617f63394a596330fa1424b10189ba6e8f25). The [parent timing](../after/summary.json) and [parent allocation](../allocations/summary.json) archives are reused unchanged. The [candidate timing](../validated/summary.json) and [candidate allocation](../validated-allocations/summary.json) trials pin `3e3507b8`. Each revision has three server-GC timing trials and three workstation-GC allocation controls, with 36 timed orders per provider and scenario in each group. The timing builds contain no diagnostic clocks. Workstation runs use only the [GC patch](../../workstation.patch).

| PostgreSQL shipping | Median time before → after | Time saved | Worker MB before → after | Allocation saved |
| --- | ---: | ---: | ---: | ---: |
| Clean | 726 → 399 ms | 45.0% | 541 → 221 | 59.2% |
| Applied, reply lost | 814 → 459 ms | 43.6% | 604 → 253 | 58.1% |
| Absent, retried | 1,055 → 625 ms | 40.8% | 791 → 377 | 52.4% |

Each figure is a median and percentages use unrounded values. MB denotes one million cumulative managed bytes in the worker. Server-GC counters failed accounting checks in both revisions. All orders remain in the timing results and only the separate workstation controls supply byte comparisons.

The three clean PostgreSQL trial medians were 764, 726 and 703 ms before and 402, 397 and 398 ms after. The revisions ran sequentially on the same Mac. One order was active at a time. These measurements do not estimate p99 or concurrent capacity.

Clean PostgreSQL store time fell from 533 to 351 ms, including a drop from 348 to 179 ms in commits. HTTP time stayed near 34 ms. Time outside the store and HTTP fell from 157 to 14 ms. The [interpreter](https://github.com/cohesivesystems/cohesive/blob/3e3507b816ef3e58b8e6ab84c7a2b41fb89a36d2/src/Cohesive.Processes/Execution/ProcessReferenceInterpreter.cs) and [compatibility validator](https://github.com/cohesivesystems/cohesive/blob/3e3507b816ef3e58b8e6ab84c7a2b41fb89a36d2/src/Cohesive.Storage/Processes/ProcessCheckpointCompatibilityValidator.cs) also fingerprint envelopes. Their individual contributions were not timed separately. The in-memory median fell from 334 to 56 ms. Its worker allocations fell from 295 MB to 3.96 MB. That provider shares the validation change and cannot recover after process loss.

## Verification and replay

Eight new trials checked 576 timed orders plus warmups and eight worker exits after an applied authorization. The [original recovery assertions](../../README.md) cover exact effect and attempt sequences, stable idempotency keys, retries, reconciliation and terminal replay. The commit replays additionally verify the complete ordered phase sequence, the split between memory and PostgreSQL calls, and the per-call time and allocation bounds. Two workstation attempts exceeded the existing quiet-host CPU limits. Both were repeated and their [hashes and CPU samples](../validated-allocations/excluded.json) are retained.

Run from the eval repository root using Python 3.13. The first two studies below replay the previously published controls.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
for study in after allocations commits commit-repeat validated validated-allocations; do
  python3 -m cohesive_evals.order_recovery_storage "$probe" "$study"
done
python3 -m unittest tests.test_order_placement -k order_recovery
```

For fresh trials, follow the [VM and collection steps](../README.md#reproduce) with the desired study name, an SDK checkout containing both pins and a new external work directory per study.
