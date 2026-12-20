# Intermittent PostgreSQL writes in durable shipping

**The stalls were real. They did not consistently follow the SDK change.** The original run stalled only on the candidate, the first repeat stalled on neither revision and the new repeat stalled only on the parent. An instrumented reproduction traced the delay to PostgreSQL waiting to synchronize its write-ahead log (WAL) during commit. We left [SDK #1205](https://github.com/cohesivesystems/cohesive/pull/1205) unchanged.

## Which revision stalled?

We counted every timed PostgreSQL store call lasting at least 50 ms. Each cell lists the three trial counts in order. [Replay](summary.json) reads all three comparisons, including every qualifying outlier.

| Comparison | [Parent dfb1451d](https://github.com/cohesivesystems/cohesive/commit/dfb1451d38830ae07ffac2b3084b896e5f3567d6) | [Receipt reuse 0a0bec7f](https://github.com/cohesivesystems/cohesive/commit/0a0bec7fae55dc0a8be1f3de50ed4a5bca2db81d) |
| --- | ---: | ---: |
| [Initial runs](../loads/README.md#initial-comparison-and-allocation-controls) | 0, 0, 0 | 6, 12, 0 |
| [First alternating repeat](../alternating/summary.json) | 0, 0, 0 | 0, 0, 0 |
| [Fresh alternating repeat](summary.json) | 0, 13, 0 | 0, 0, 0 |

In the [second parent trial](baseline/second.json.gz), eight renewals, four commits and one initialization stalled. The longest renewal took **2,021 ms**, the longest commit **1,835 ms**. No candidate store call exceeded 23 ms. The CPU gate measures competing host activity and cannot guarantee low disk latency.

## Fresh native results

We ran each revision three times with server GC and fresh databases on the same Mac in a dedicated Linux guest. Launch order was parent then candidate, candidate then parent, parent then candidate. These workers had no diagnostic patches or changes to server settings. Each row shows the median of 36 timed orders per revision and store.

| Payment outcome | PostgreSQL parent | PostgreSQL candidate | Paired reduction | Memory control, parent → candidate |
| --- | ---: | ---: | ---: | ---: |
| Clean | 353.9 ms | 299.4 ms | 17.7% | 50.8 → 51.0 ms |
| Applied, reply lost | 401.0 ms | 347.2 ms | 14.5% | 67.5 → 66.9 ms |
| Absent, retried | 540.4 ms | 471.8 ms | 17.1% | 82.2 → 79.3 ms |

The percentages use the median of nine ratios of corresponding four-order batch medians per scenario. The candidate was faster in all 27 PostgreSQL batches, including all 18 in the two pairs without stalls. Batches within a trial share a worker. The stalled parent trial can inflate the estimated improvement. For sizing the typical gain, the [earlier repeat without stalls](../loads/README.md#alternating-comparison) measured 14.4–15.3%. These serial orders cannot establish a whole-order p99 or a concurrent throughput limit.

## What happened during a stall

The initial [candidate archive](../restored/summary.json) contains 18 PostgreSQL store calls of at least 50 ms across the first two timing trials. Seven were commits, ten were worker lease renewals and one was initialization. No standalone load crossed 50 ms. The longest was a 1,955 ms commit during a retry. Those trials measured the outer call only. The threshold describes individual calls and never excludes an order.

We reproduced the symptom while collecting a separate [candidate diagnostic](../wal-candidate/summary.json). The Mac exceeded the physical CPU limit during this attempt. Its [raw data](../wal-candidate/excluded/first-0.json.gz) and [CPU samples and digest](../wal-candidate/excluded.json) are retained separately for diagnosis. It contributes **zero orders** to any performance comparison.

| Longest reproduced transaction, a lease renewal | Elapsed |
| --- | ---: |
| Open transaction and reconstruct current checkpoint | 0.95 ms |
| Apply the reference operation and prepare new pages | 2.79 ms |
| Persist pages and update the root | 0.64 ms |
| Await PostgreSQL COMMIT | 1,841.84 ms |
| Total through commit | 1,846.21 ms |

During that last interval PostgreSQL reported one WAL synchronization lasting **1,841.51 ms**, one WAL write taking 0.003 ms and the worker recorded no GC pause. These observations overlap the transaction intervals. The other seven slow writes followed the same pattern. Across all eight, a single sync per write accounted for **3,243.04 of 3,245.25 ms** of commit time. Each sync was within 0.4 ms of the corresponding commit. The largest GC pause on any of those eight writes was 0.39 ms.

PostgreSQL was waiting for durable storage. Disabling synchronous commit would change the acknowledgement guarantee. Retrying an ambiguous commit could add work during a storage delay. We kept the existing transaction, publication, replay and evidence rules. The trace identifies the wait, but cannot distinguish the underlying drive, VM scheduling or competing I/O. The original 18 calls had no WAL probes, so this reproduction cannot assign a cause to each of them individually.

## Quiet-host diagnostics

The [SDK overlay](../wal/writes.patch) times through the successful transaction commit. It then asks the same backend to publish statistics and reads the cluster's cumulative `pg_stat_wal` counters. The [driver overlay](../wal/clock.patch) associates each reading with the enclosing operation. Counter collection happens after the timed transaction and adds overhead to the diagnostic order. No diagnostic order enters the uninstrumented comparison.

Each revision ran 36 timed PostgreSQL orders and 36 memory controls in a separate trial with a fresh database. Both measured 1,332 physical writes, including 36 initializations, 36 worker acquisitions, 756 commits and 504 renewals. The server ran PostgreSQL 17.10 with `fsync=on`, `synchronous_commit=on`, `wal_sync_method=fdatasync` and `track_wal_io_timing=on`.

| Per physical write | Parent median | Candidate median | Parent p99 | Candidate p99 | Parent max | Candidate max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Transaction through commit | 5.28 ms | 4.55 ms | 22.71 ms | 18.72 ms | 30.93 ms | 23.51 ms |
| Await COMMIT | 0.37 ms | 0.34 ms | 1.02 ms | 0.58 ms | 8.56 ms | 8.96 ms |
| WAL sync delta | 0.24 ms | 0.22 ms | 0.63 ms | 0.38 ms | 6.37 ms | 4.38 ms |

The [parent](../wal-parent/summary.json) had exactly one sync between readings for 1,324 writes, the [candidate](../wal-candidate/summary.json) for 1,323. Background activity in a dedicated cluster can add syncs, so we report observed deltas and restrict single-sync attribution to windows with exactly one. These maxima and nearest-rank p99s describe these samples only. Two [rejected parent attempts](../wal-parent/excluded.json) did not reproduce the large stalls. A busy CPU sample alone is insufficient to predict a slow commit.

## Correctness and replay

The six timing trials and two separate diagnostic trials checked **576 timed orders** (288 PostgreSQL and 288 memory controls), plus warmups and eight worker restarts. The [recovery checks](../../README.md#correctness-and-restart) verify HTTP attempts and idempotency keys, one effect each for reservation, payment and booking, four model-bound activations, three consumed replies, terminal traces and replay. They also check reconciliation after the worker dies following payment. We retained all server GC counter anomalies and make no allocation claim here.

Six attempts failed the physical CPU gate and were repeated at the same index. The [three parent timings](baseline/excluded.json) and three diagnostic attempts linked above keep their raw trials, hashes and CPU data apart from the qualifying samples. Replay checks the rejected attempts against the same binary, service and recovery contract and confirms the CPU failure. Silent reuse of a qualifying file as an exclusion fails replay.

Run from the eval repository root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
for study in wal-parent wal-candidate stalls; do
  python3 -m cohesive_evals.order_recovery_storage "$probe" "$study"
done
python3 -m unittest tests.test_order_placement -k order_recovery
```

For fresh collection use the [dedicated VM instructions](../README.md#reproduce) and append `--sdk /path/to/cohesive --work /new/scratch/"$study"` to each study command. The SDK checkout must contain both pins. Repeating a collection does not guarantee another stall. To investigate the underlying storage further, correlate WAL synchronization with guest and physical disk latency during the same interval.
