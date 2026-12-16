# Did asynchronous integer decoding regress basket p99?

**The earlier p99 regression did not reproduce when the two adapters ran in the same process.** Keep [SDK 771ec2ad](https://github.com/cohesivesystems/cohesive/commit/771ec2ade9c204b5042827b0aaedd8bfaec9ccf6). Its p99 was 2.57% lower in batches and 0.52% lower when interleaved against two copies of [c053f6c3](https://github.com/cohesivesystems/cohesive/commit/c053f6c36573b2368e15482fe57618f27d9ff99e). Differences between identical readers were of similar size, so these measurements support keeping the allocation savings without claiming a general latency improvement.

## Both SDKs in one process

| [Paired basket p99](adapters/summary.json) | Batched | Interleaved |
| --- | ---: | ---: |
| New vs mean of previous readers | −2.57% | −0.52% |
| Median paired difference | −3.07 µs | −0.74 µs |
| Blocks with lower new p99 | 24/36 | 23/36 |
| New vs previous | −1.83% | −0.30% |
| New vs independent copy | −1.98% | −1.16% |
| Independent copy vs previous | −2.16% | −1.20% |
| Mean of previous readers vs C# | +5.98% | +8.69% |
| New vs C# | +2.39% | +8.19% |

The new adapter had a lower median paired p99 in four of six batched processes and five of six interleaved processes. Individual process effects ranged from −10.78% to +4.79% batched and −3.61% to +1.84% interleaved. The two copies of the previous adapter provide a check on timing variability. Six processes cannot rule out small regressions. A gap to C# remains on both schedules.

## Alternating runs

| Measure | Previous vs C# | New vs C# | Matched change | Pairs favoring new |
| --- | ---: | ---: | ---: | ---: |
| Matrix p50 | +12.37% | +11.91% | −1.32% | 3/6 |
| Matrix p99 | +7.00% | +5.14% | −2.86% | 4/6 |
| Matrix bytes | +2.32% | −12.65% | −14.64% | 6/6 |
| Batched p99, concise | +7.96% | +3.27% | −5.53% | 4/6 |
| Batched p99, explicit | +5.97% | +11.79% | +6.97% | 2/6 |
| Batched p99, explicit copy | +5.94% | +6.95% | −1.04% | 4/6 |
| Interleaved p99, concise | +5.05% | +7.84% | +1.98% | 2/6 |
| Interleaved p99, explicit | +5.79% | +6.55% | +0.73% | 3/6 |
| Interleaved p99, explicit copy | +4.72% | +5.91% | +0.79% | 3/6 |

The [matrix pairs](summary.json) show substantial changes in execution speed. The median paired raw SDK p99 rose 38.56% and C# rose 29.01%. Within each process we matched the SDK and C# in each round first. The resulting relative p99 change ranged from −20.40% to +16.21% across the six pairs. Each round has only 128 calls per reader, so p99 is the second slowest observation.

In the larger basket-only samples, the concise interleaved effect was −2.62% with the previous build first and +2.29% with the new build first. Even the two identical explicit preparations disagreed on direction in batches. This makes the separate-process evidence insufficient to attribute a small change to integer decoding.

Allocations were consistent. The median of the six process medians fell from 2,923 to 2,493 bytes per basket. C# moved from 2,865 to 2,856. Matched allocation savings against the old reader ranged from 14.47% to 14.88% after accounting for C#.

## What we held constant

The [original comparison](../integer/README.md) used separate controls before and after the new SDK. The concise basket p99 gap to C# rose to 8.91%, above the controls at 6.24% and 0.82%. The two controls ran the same binary, but its own p99 went from 94 to 270 µs.

We reused the original [row workspace](../rows/README.md) and [integer decoder](../integer/README.md) builds. The [SDK diff](https://github.com/cohesivesystems/cohesive/compare/c053f6c36573b2368e15482fe57618f27d9ff99e...771ec2ade9c204b5042827b0aaedd8bfaec9ccf6) changes only buffered integer decoding, workspace scratch and tests. The [alternating runs](inputs.json) checked all 21 managed DLL hashes for each of four original clients. The builds have identical SQL, query and PostgreSQL artifact fingerprints. All processes use PostgreSQL 17.10 and .NET 10.0.13 on Linux in Docker on macOS, with one pooled connector, normal resets and auto-prepare. The eight ordered lines are verified outside the timed calls.

### Alternating processes

The [schedule and reducer](../../../../../../../cohesive_evals/order_details/basket_tail.py) run six adjacent pairs per workload with a fresh Linux process and database per launch. The previous build leads pairs 1, 3 and 5. Both members of a pair use the same trial index, reader order and warm-up. The nine-case matrix repeats its three indices with reversed leadership. The basket-only runs cover the six preparation orders of concise, explicit and a second explicit reader.

Each process produces a median of within-round SDK/C# ratios. For each pair we divide the new process ratio by the old one, then take the median across six pairs. A negative percentage favors the new reader. Dividing the two column medians gives a different estimate. Raw changes use the same process pairing without normalizing by C#. A fresh process and database can introduce variation even in adjacent launches.

### Same-process check

The [adapter probe](../adapters.patch) reuses the [balanced basket schedule](../compare.patch). It loads each adapter in a separate .NET assembly load context. Both versions use the concise query, the same SDK dependencies, Npgsql data source, prepared plan cache and database. A second copy of the previous adapter is prepared independently. We check the loaded adapter hashes, compiled projection, SQL and fingerprints in every process.

Each of six processes uses a different preparation order. Two warm-up blocks precede 12 measured blocks alternating batches of 128 and single-call interleaving. Each block uses all 24 reader permutations with 128 calls per reader in each. The p99 is the 3,042nd of 3,072 ordered times per reader in each block. We compare the new p99 to the mean of the two old p99s within each block, then take the median of 36 ratios per schedule. We also compare the two old preparations directly to gauge variation. Blocks in a process are correlated. Sharing a process also shares GC pauses, so this is a diagnostic for the read path.

The runs cover 331,776 timed matrix operations, 1,769,472 basket-only calls in alternating processes and 884,736 in the same-process check. The 2,985,984 total includes all readers and excludes warm-ups. These serial calls do not measure concurrent HTTP traffic.

## Replay and collect

From the eval checkout, replay the [alternating pairs](summary.json) and [same-process blocks](adapters/summary.json) offline with Python 3.13.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/authoring/basket"
profile="$probe/profile_allocations.py"
python3.13 -B "$profile" "$root/tail" --study basket-tail --baseline "$root"
python3.13 -B "$profile" "$root/tail/adapters" --study basket-adapters --baseline "$root"
python3.13 -B "$probe/order/test_prepared.py" -k basket
```

To collect, set `rows` and `integer` to the original work directories from the [previous](../rows/README.md#collect) and [new](../integer/README.md#collect) collections. Each contains the compiled `concise/matrix` and `shared/matrix` directories. Rebuilding can change hashes. For local rebuilds use matching local manifests and definitions, as shown below. Use Docker and .NET 10, and run the two studies sequentially.

```sh
work=$(mktemp -d)
mkdir -p "$work/clients" "$work/baseline/rows" "$work/baseline/integer"
ln -s "$rows" "$work/clients/rows"
ln -s "$integer" "$work/clients/integer"
for revision in rows integer; do
    for client in concise shared; do
        ln -s "$work/clients/$revision/$client/results" "$work/baseline/$revision/$client"
    done
done
python3.13 -B "$profile" "$work/clients" --study basket-tail --baseline "$work/baseline" --work "$work/paired"
python3.13 -B "$profile" "$work/clients" --study basket-adapters --baseline "$work/baseline" --work "$work/adapters"
```
