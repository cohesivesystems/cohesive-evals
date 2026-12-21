# Bounded checkpoint reuse in a shared PostgreSQL adapter

[SDK #1242](https://github.com/cohesivesystems/cohesive/pull/1242) increased paired throughput **28.7% at four lanes and 32.7% at eight** while preserving the single shared adapter. Both widths improved in all 18 paired rounds. At one lane, throughput fell **3.5%** and latency was more variable. The [adjacent-order follow-up](serial/README.md) found a 0.4% higher service rate on the same SDK and strong evidence of unequal host load in these earlier one-lane batches. The direction of the p99 difference remains uncertain.

## What changed

When orders A and B interleave, reading B used to replace A's only verified checkpoint. The [load profile](../loads/README.md) found another order in that slot on 2,622 of 2,952 eight-lane loads. The [new reader selection](https://github.com/cohesivesystems/cohesive/blob/9b186974d1bce2d7e5ac1de926fa277649c8b391/src/adapters/Cohesive.Adapters.Postgres/PostgresProcessDurableStorePaging.cs) keeps up to 16 readers per store, keyed by process instance and evicted in admission order. The lock covers selection only. Each reader holds its last verified aggregate and private canonical bytes through a weak reference. Collection or eviction can cause another full decode. The bound covers reader count, not memory used by concurrent operations.

The adapter still reads the current root and pages, checks sizes and fingerprints, and verifies identity before caching a reconstruction. Reuse still requires matching canonical bytes for the whole aggregate or for each retained receipt. Leases, fences, transaction boundaries and recovery evidence are unchanged. [SDK tests](https://github.com/cohesivesystems/cohesive/blob/9b186974d1bce2d7e5ac1de926fa277649c8b391/src/Cohesive.Tests/Postgres/PostgresProcessDurableStoreTests.cs) cover shared readers, eviction during a read, wrong identity, byte limits, corruption, rollback and worker ownership.

## Native results

The [parent](baseline/inputs.json) uses [43706808](https://github.com/cohesivesystems/cohesive/commit/437068088118b4c3eb0520599f6725747f351ff6). The [candidate](candidate/inputs.json) uses [9b186974](https://github.com/cohesivesystems/cohesive/commit/9b186974d1bce2d7e5ac1de926fa277649c8b391). Both use the same [shared-adapter driver](../parallel.patch) with no phase clocks or per-lane adapter override.

| Lanes | Paired load time change | Paired order latency change | Paired throughput change | Faster throughput rounds |
| ---: | ---: | ---: | ---: | ---: |
| 1 | +7.1% | +2.2% | −3.5% | 5/18 |
| 4 | −29.8% | −21.3% | +28.7% | 18/18 |
| 8 | −27.9% | −24.0% | +32.7% | 18/18 |

The [replay](summary.json) pairs batches by sweep, trial, round and lane count. It computes latency changes from the median ratio of batch medians and throughput changes from the median ratio of equal-work completion rates. Each trial shares one worker process across its three rounds. There are six independent trial pairs.

| Lanes | Orders/s | Median order | Order p99 | Median cumulative load time per order |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2.77 → 2.59 | 335 → 361 ms | 494 → 753 ms | 80.6 → 87.4 ms |
| 4 | 6.33 → 8.01 | 578 → 466 ms | 869 → 759 ms | 179.2 → 126.7 ms |
| 8 | 8.53 → 11.15 | 852 → 651 ms | 1,276 → 1,112 ms | 262.8 → 192.1 ms |

These absolute results pool all 432 orders per cell. Rates divide orders by total batch wall time, so ratios of these columns can differ from the paired changes above. At eight lanes median total time in store calls fell from 787 to 589 ms and HTTP time stayed near 45 ms. Reads within commits, renewals and acquisitions can also benefit from separate histories.

### One-lane sensitivity

We repeated the full three-pair schedule with the same [parent](repeat/baseline/inputs.json) and [candidate](repeat/candidate/inputs.json) binaries after seeing two slower one-lane trials.

| Lanes | First sweep throughput change | Repeat throughput change | First sweep order latency change | Repeat order latency change |
| ---: | ---: | ---: | ---: | ---: |
| 1 | −5.7% | −1.7% | +7.6% | +1.3% |
| 4 | +31.9% | +26.4% | −23.1% | −16.8% |
| 8 | +32.2% | +33.2% | −24.3% | −23.7% |

The one-lane slowdown was smaller in the repeat but remained visible. The five slowest candidate orders at this width all came from round 2 (zero-based) of [the first repeat trial](repeat/candidate/first.json.gz). With 432 orders per cell the nearest-rank p99 is the fifth slowest sample. The slowest order took 846 ms and its longest individual store call took 31 ms. These timings cannot isolate the cause or attribute it to a particular storage event. No latency outlier was removed.

## Protocol and verification

Each sweep alternates fresh processes and PostgreSQL 17.10 databases, running parent first, candidate first, then parent first. Each worker runs the same rotating widths and eight orders per payment outcome in every 24-order batch. The [fixture](../README.md#execution-and-replay) checks actual concurrency, exact HTTP attempts, reservation, authorization and booking effects, four model-bound activations, consumed replies, terminal traces and replay. Each trial kills a worker after payment and recovers the order in another process.

The two sweeps verified **2,592 timed orders**, 468 warmups and 12 restarts. One [excluded repeat attempt](repeat/baseline/excluded.json) exceeded the host CPU limit. Its [raw file](repeat/baseline/excluded/third-0.json.gz) is verified separately. Fresh trials use the [dedicated guest protocol](../../../order-placement/README.md). This measures independently owned orders with at most eight active lanes. Higher concurrency, retained memory and competing ownership require separate tests. The [durability comparison](durability.md) explains how this fixture differs from the Rust and Restate studies.

Run from the eval repository root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_parallel "$probe" --cache
python3 -m unittest tests.test_order_placement -k order_recovery
```

For a fresh collection, append `--sdk /path/to/cohesive --work /new/scratch/shipping-cache` to the module command. The SDK checkout must contain both commits. Replay checks trial hashes, driver sources, environment, rotation order, host eligibility and identical binaries across the two sweeps.
