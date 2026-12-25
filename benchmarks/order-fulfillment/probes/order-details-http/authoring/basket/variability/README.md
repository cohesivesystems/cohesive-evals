# Checking the basket p99 regression

**The earlier 5.92% increase did not reproduce. The evidence favors benchmark noise.** Repeating the short matrix with the exact same binaries reversed the result. When the two SDKs shared a process and exchanged positions, the longer p99 estimate changed by −0.27% batched and −0.56% interleaved. Allocation savings held in all six fresh matrix pairs. Keep [SDK 5c971b2b](https://github.com/cohesivesystems/cohesive/pull/835) unchanged.

## How much can p99 move without a code change?

The [position-swap study](crossover/summary.json) gives each SDK a turn as two independently prepared copies in the same process. Each row below uses the same measured calls grouped at different resolutions. The SDK change column compares the new version with the previous one after balancing both placements. The duplicate column measures the typical unsigned difference between two readers running **identical code**.

| Window per reader | Batched SDK change | Batched duplicate spread | Interleaved SDK change | Interleaved duplicate spread |
| --- | ---: | ---: | ---: | ---: |
| p99 over 128 calls | −1.22% | 18.97% | −1.39% | 13.60% |
| p99 over 3,072 calls | +0.23% | 6.48% | −0.43% | 3.72% |
| **p99 over 18,432 calls** | **−0.27%** | **3.94%** | **−0.56%** | **1.50%** |
| p50 over 18,432 calls | −0.36% | 0.42% | −0.55% | 0.27% |

At 128 calls the nearest-rank p99 is the second-slowest observation. At 18,432 calls there are 184 observations above that rank. The identical-reader gap shrank substantially when we used longer windows. The SDK difference stayed small in either placement. At the longest window, the candidate's median effect was +0.08% and −0.15% in the two batched layouts, and −0.52% and −1.17% in the interleaved layouts.

The six position-balanced batched pairs ranged from −4.78% to +6.84%, with three faster and three slower. All six interleaved pairs favored the candidate, ranging from −3.42% to −0.07%. A small batched regression remains possible. The data do not support claiming a general p99 improvement either.

For future basket changes, use the long, position-balanced comparison for p99 decisions. Keep the nine-case matrix for allocation, behavior and broader regression checks. A short-window p99 alert warrants a repeat before changing the SDK.

## The short matrix reversed

| Concise reader | [Earlier paired change](../async/tail/summary.json) | [Fresh paired change](repeat/summary.json) | Fresh pairs lower | Fresh raw SDK change | Fresh raw C# change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Matrix p99 | +5.92% | −10.88% | 4/6 | −0.18% | +0.14% |
| Matrix p50 | −3.26% | −2.08% | 4/6 | −0.18% | −0.08% |
| Matrix bytes per read | −10.00% | −10.18% | 6/6 | −10.01% | +0.11% |
| Longer batched p99 | +1.54% | +1.63% | 3/6 | +23.84% | +17.37% |
| Longer interleaved p99 | +0.03% | +0.65% | 3/6 | −1.59% | −1.63% |

The first two numeric columns compare each SDK with the C# control from its own process, then compare those ratios across matched processes. The earlier short matrix showed a worse ratio in five pairs. Its raw SDK p99 fell 0.98% while raw C# p99 fell 4.02%. This time the relative effect reversed even though the median raw SDK change was again close to zero. Both runs used the same client binaries.

The longer batched estimate was positive in both studies. It was sensitive to launch order. In the repeat the ratio **fell 3.70% when the previous version started first and rose 7.09% when the candidate started first**. In the earlier study the signs reversed. There were large movements common to both readers. In the second fresh batched pair, the [recorded process medians](repeat/summary.json) shifted from 489 to 922 µs for the SDK and 466 to 911 µs for unchanged C#. We retained that pair. These timings do not identify which host, database or scheduling event caused the disturbance.

Allocation savings were repeatable. The new reader used a median 1,915 bytes per basket across six fresh matrix processes against 2,129 on the previous SDK and 2,889 on the candidate's C# control. The paired allocation gap to C# was −33.59%. These are fresh process medians, distinct from the earlier 1,890-byte concise result.

## What the two tests isolate

The earlier [asynchronous reader study](../async/README.md) compared [45289e9d](https://github.com/cohesivesystems/cohesive/commit/45289e9d6e4d52d9f7ad0e66e505a7cffafff341) with [5c971b2b](https://github.com/cohesivesystems/cohesive/commit/5c971b2bff21a75b999e3da541706f555ef9ea91). It found a 5.92% increase in the median paired SDK/C# p99 ratio in the short matrix. The two adapters in a shared process gave mixed results. This follow-up keeps both SDKs, the four benchmark clients, query definitions, connection resets, byte limits, fixture and workload unchanged.

1. **Repeat the original comparison.** The [24 new processes](repeat/inputs.json) run the previous and candidate binaries in adjacent pairs on fresh PostgreSQL databases, alternating which version starts each pair. Six pairs run the nine-operation matrix, then six pairs run the longer basket client. The matrix uses 12 rounds of 128 calls per arm per case. The longer client uses six blocks per schedule with 3,072 calls per arm per block. All result checks run outside the timers. Replay compares build hashes with [the first run](../async/tail/inputs.json) and rejects reused samples.
2. **Reverse the adapters.** The [12 additional processes](crossover/inputs.json) run the same [adapter client](../adapters.patch) on a single reset-enabled pooled connector. Both versions share the database, prepared plans, Npgsql and the rest of the dependency graph. Each process loads one version twice in separate assembly contexts, providing an identical-code control. In the other process of each pair we exchange just the two isolated PostgreSQL adapter DLLs. Every pair uses the same preparation order twice. The six pairs cover all preparation orders, with the first layout alternating across pairs. The client reports the actual loaded hashes. Replay verifies the two copies, the single opposing build and the compiled query definitions.

### Reading the numbers

For alternating processes, first take the median of each process's SDK/C# ratios over corresponding rounds or blocks. Divide the candidate ratio by the previous ratio in each pair and take the median across six pairs. Raw columns compare each reader's own process medians without normalization. The columns use different medians and need not divide into each other.

In the reversed test, the historical labels `rows` and `clone` load the duplicated version. The label `integer` loads the remaining version. Compute the quantile for each arm separately. Use the geometric mean of the duplicates as that version's time and always divide new time by old time. At shorter windows summarize the ratios by their median within each process. For each pair take the geometric mean of the two opposite-layout ratios to cancel a stable multiplicative position effect. Report the median of the six pair effects. A synthetic test gives the single slot a 2× penalty and the candidate a 10% slowdown and recovers the 10% slowdown.

The identical-reader spread is the larger of the duplicate times divided by the smaller, minus one. We take the median over windows within each process and then across processes. This is an unsigned noise diagnostic. Use it to gauge repeatability at each window size. It cannot establish statistical significance. Process-wide p99 pools the raw calls for one schedule and arm before taking the quantile. It weights slow periods differently from a median of shorter-window p99s. No calls are trimmed. The six pairs share a machine, and 144 short windows in a process are not independent experiments.

These are serial native calls under .NET 10.0.13 and PostgreSQL 17.10 in Linux containers on macOS. The 24 alternating processes cover 2,101,248 timed operations and the 12 reversed processes cover 1,769,472. The total is **3,870,720 checked timed operations**, excluding warmups.

## Validation outside the timers

Both archives replayed offline. The eval suites passed 296 tests and skipped one optional dispatch test. The live PostgreSQL suite passed 587 tests with 10 skips after disabling xUnit collection parallelism, including the nested reader's exact and over-limit cases.

Two parallel suite runs on fresh databases encountered PostgreSQL error 23505 on `pg_namespace_nspname_index` during `PostgresProcessDurableStore.EnsureCreatedAsync`. The first affected the machine reaction lifecycle and recovery tests and the second affected lifecycle only. These tests create the same default schema. The serial run used the same compiled tests. This separate setup race remains open. All timed runs used their own fresh databases and completed successfully.

## Replay

From the eval checkout with Python 3.13, verify the archived measurements and saved summaries.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
profile="$probe/profile_allocations.py"
root="$probe/authoring/basket"
python3.13 -B "$profile" "$root/variability/repeat" --study async-tail --baseline "$root"
python3.13 -B "$profile" "$root/variability/crossover" --study basket-variability --baseline "$root"
python3.13 -B "$probe/order/test_prepared.py" -k basket_variability
```

## Fresh collection

Use Docker and .NET 10. Set `paired` to the paired work directory from the [asynchronous decoder collection](../async/README.md#collect). The published baseline requires the exact saved binaries. For rebuilt clients use their corresponding local manifests, including the original adapter run, as shown below. Keep both collections serial.

```sh
work=$(mktemp -d)
mkdir -p "$work/base/typed" "$work/base/async/tail"
for revision in typed async; do
    for arm in concise shared; do
        ln -s "$paired/clients/$revision/$arm/results" "$work/base/$revision/$arm"
    done
done
ln -s "$paired/adapters/results" "$work/base/async/tail/adapters"
python3.13 -B "$profile" "$paired/clients" --study async-tail --baseline "$work/base" --work "$work/repeat"
python3.13 -B "$profile" "$paired/adapters" --study basket-variability --baseline "$work/base" --work "$work/crossover"
```
