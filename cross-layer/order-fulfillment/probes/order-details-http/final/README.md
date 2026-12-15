# Archived Order Details study with aligned partition DDL

These measurements cover the earlier schema change at `5067a665`. The [subsequent query comparison](../column/README.md) keeps both schemas on their original defaults. The `--partition` option still reproduces this earlier experiment.

**Compact ordering alone left a latency gap to C#.** Matching the partition collation to the query narrowed the eight-child gap from **37.3% to 5.7%**. At 512 children, the aligned reader was effectively tied with C# for sequential IDs and 1.9% slower for random IDs.

Two separate native comparisons used the three published commits in [Cohesive #686](https://github.com/cohesivesystems/cohesive/pull/686). Each used its own conventional C# control. All **194,400 timed responses** matched the expected status and body.

**Reading the tables.** HTTP times are medians of 36 batch medians. Each change is the median of 36 latency ratios calculated within the same round, expressed as a percentage. Negative means faster. Parentheses count rounds won by the first reader. The rounds share three sets of hosts. Compare readers within each study, since absolute timings changed between trials.

## Child ordering

The [ordering study](order/sdk.json) compared tuple sorting (`decode`, [`ac68738e`](https://github.com/cohesivesystems/cohesive/commit/ac68738e382bec15c1dbdc54b8ed12b1c35f4b43)) with compact prefix sorting (`direct`, [`631a137a`](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026)). Both used database-default partition collation.

| Children | C# (µs) | Tuple (µs) | Compact (µs) | Tuple vs C# | Compact vs tuple | Compact vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 317.4 | 428.7 | 421.9 | +32.6% (1/36) | +0.4% (15/36) | +34.1% (1/36) |
| 512 sequential | 705.7 | 758.0 | 770.2 | +14.0% (2/36) | −2.1% (24/36) | +10.8% (0/36) |
| 512 random hex | 723.6 | 829.2 | 815.3 | +13.3% (4/36) | −3.2% (28/36) | +8.6% (7/36) |

At 512 children, the median paired change favored compact ordering over tuple sorting in every trial for both ID patterns. C# remained faster. The eight-child control uses tuple sorting in both builds because the compact path starts at 32 children.

The 512-child sequential case illustrates why pairing matters. Dividing 770.2 µs by 758.0 µs suggests a slowdown. Those medians can come from different rounds. In matched rounds compact ordering won 24 of 36 and reduced median paired latency by **2.1%**.

## Partition collation

The [collation study](partition/sdk.json) compared the same compact reader with database-default text partition collation (`default_collation`, [`631a137a`](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026)) and aligned `C` collation (`c_collation`, [`5067a665`](https://github.com/cohesivesystems/cohesive/commit/5067a6653fe349135beba517eef6d6499e5585ec)). The query already compared the partition key under `C`. Both schemas had the same primary key and reservation index.

| Children | C# (µs) | Default (µs) | Aligned (µs) | Default vs C# | Aligned vs default | Aligned vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 296.4 | 407.2 | 315.0 | +37.3% (1/36) | −22.5% (35/36) | +5.7% (5/36) |
| 512 sequential | 592.2 | 661.5 | 595.0 | +11.3% (1/36) | −10.0% (32/36) | −0.1% (19/36) |
| 512 random hex | 628.1 | 712.1 | 638.8 | +12.4% (5/36) | −9.1% (29/36) | +1.9% (12/36) |

In all three collation trials, PostgreSQL switched from a sequential scan of 4,103 orders to an index scan using both `partition_key` and `order_id`. Shared block hits on the order scan fell from 31 to three. The aligned plan used the existing `cohesive_orders_pkey`. The C# order scan used `orders_pkey` and also hit three blocks.

With eight children, aligning the collation reduced latency by **22.5%** and won 35 of 36 rounds. The remaining 5.7% gap to C# was larger than the [earlier pinned result](../partition/README.md#rerun-from-published-sdk-commits) of 2.9%. The starting gap also differed between runs. At 512 sequential IDs, the 0.1% advantage over C# changed direction in the third trial. At 512 random IDs, the paired comparisons favored C# in each trial.

## Variation across trials

Each cell lists trials 1, 2 and 3 in order. Each percentage covers 12 paired rounds on one set of hosts.

### Ordering

| Children | Compact vs tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | +1.9% / −1.3% / −0.4% | +34.1% / +35.5% / +26.3% | +32.3% / +37.3% / +25.5% |
| 512 sequential | −1.6% / −4.5% / −1.1% | +9.7% / +10.3% / +13.1% | +12.4% / +16.1% / +16.6% |
| 512 random hex | −2.3% / −3.2% / −4.8% | +9.5% / +10.0% / +6.2% | +12.4% / +16.0% / +10.6% |

### Collation

| Children | Aligned vs default | Aligned vs C# | Default vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −22.1% / −23.0% / −21.8% | +4.3% / +5.9% / +6.4% | +35.4% / +38.1% / +37.7% |
| 512 sequential | −8.5% / −10.4% / −10.8% | −0.1% / −0.3% / +1.9% | +10.8% / +11.3% / +13.6% |
| 512 random hex | −9.3% / −9.0% / −9.2% | +1.8% / +2.8% / +1.2% | +12.2% / +13.4% / +6.2% |

## Service costs

HTTP times are trial medians of batch medians. CPU and managed allocations are per-request means from process counters around each batch. They include background work in the service and exclude the client and PostgreSQL. Multiple threads can use more CPU time than the elapsed request time.

### Ordering costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 306 / 315 / 392 | 354 / 409 / 455 | 6,402 / 6,409 / 6,409 |
| 8 sequential | Tuple | 402 / 430 / 493 | 404 / 462 / 517 | 9,918 / 9,919 / 9,914 |
| 8 sequential | Compact | 408 / 405 / 485 | 432 / 462 / 499 | 9,864 / 9,862 / 9,862 |
| 512 sequential | C# | 641 / 695 / 785 | 856 / 868 / 974 | 129,248 / 129,289 / 129,245 |
| 512 sequential | Tuple | 713 / 732 / 921 | 886 / 910 / 1,039 | 103,446 / 103,401 / 103,386 |
| 512 sequential | Compact | 697 / 733 / 884 | 880 / 881 / 1,036 | 103,329 / 103,286 / 103,271 |
| 512 random hex | C# | 664 / 694 / 872 | 831 / 834 / 954 | 160,698 / 160,682 / 160,604 |
| 512 random hex | Tuple | 755 / 827 / 938 | 994 / 1,038 / 1,144 | 124,023 / 123,987 / 123,983 |
| 512 random hex | Compact | 727 / 770 / 910 | 1,009 / 1,022 / 1,148 | 123,919 / 123,883 / 123,864 |

Compact ordering allocated about 20% less than C# for 512 sequential IDs and 23% less for random IDs. Tuple sorting already had nearly the same allocation advantage. The random-ID case averaged roughly 1,060 µs of application CPU per compact request versus 873 µs for C#.

### Collation costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 303 / 288 / 296 | 389 / 353 / 383 | 6,412 / 6,401 / 6,414 |
| 8 sequential | Default | 414 / 399 / 410 | 456 / 398 / 441 | 9,858 / 9,859 / 9,865 |
| 8 sequential | Aligned | 321 / 305 / 317 | 404 / 390 / 422 | 9,857 / 9,860 / 9,862 |
| 512 sequential | C# | 605 / 576 / 592 | 841 / 737 / 799 | 129,275 / 129,306 / 129,314 |
| 512 sequential | Default | 682 / 647 / 718 | 880 / 835 / 897 | 103,327 / 103,360 / 103,313 |
| 512 sequential | Aligned | 615 / 575 / 638 | 811 / 740 / 819 | 103,202 / 103,234 / 103,184 |
| 512 random hex | C# | 643 / 612 / 682 | 845 / 764 / 863 | 160,664 / 160,689 / 160,620 |
| 512 random hex | Default | 739 / 696 / 727 | 972 / 880 / 928 | 123,914 / 123,927 / 123,904 |
| 512 random hex | Aligned | 689 / 621 / 676 | 969 / 819 / 890 | 123,827 / 123,890 / 123,865 |

The aligned reader used about 790 µs of service CPU per request for 512 sequential IDs, close to C# at 792 µs. For 512 random IDs it used 893 µs versus 824 µs. The two Cohesive readers allocated nearly the same amount in each case.

## Measurement and verification

The [native launcher](../order/run_native.py) ran the ordering suite first, then built and ran the collation suite in a separate directory. Each comparison had three trials, each with three fresh .NET Kestrel services, three disposable PostgreSQL instances and a persistent HTTP/1.1 connection per service. The same shuffled fixture had 35,805 reservations and 4,102 distinct reservation order IDs. All services used a plain B-tree on the reservation order ID. The Npgsql pool had one connection per service, 32 auto-prepare slots and a 12-use threshold.

Startup, fixture checks, 3,000 warmup requests per host and plan inspection were outside the timed batches. Each trial used 12 rounds with rotating and reversing reader order and alternating case order. Each reader served 300 serial requests per case per round. The [client](../../../../../cohesive_evals/order_details/fixture.py) stopped the timer after receiving the full response, then compared status and body bytes to shared references validated against independently constructed objects. These numbers describe warm, single-client reads. Concurrent throughput and cold-start performance remain unmeasured.

The [lookup probe](../hot/LookupProbe.cs.in) recorded a verbose plan and the SDK's table bindings before sampling. The captured statements and parameter types matched the earlier [protocol validation](../order/validation/first/prepared.json). The [verifier](../../../../../cohesive_evals/order_details/prepared.py) checks that only the PostgreSQL adapter differs between the two Cohesive builds in each experiment. The compact revision was built separately for the two suites. The two DLLs embed different build paths and have distinct hashes, recorded in the adapter manifests. The collation study also ran `EXPLAIN ANALYZE EXECUTE` on the eight-child lookup after the final counter snapshot.

Across the 18 sessions, the generic plan counter rose from 2,994 to 13,794 and the custom count stayed at five. That accounts for 10,800 prepared executions per session, 97,200 per comparison. The [replay test](../order/test_prepared.py) recomputes both summaries and checks the fixture, image, SQL, parameter types, boundary responses and recorded scans.

Both candidates passed the untimed strict projection guard through 1,025 children. Transaction reads succeeded at eight rows and 344 bytes. The guard rejected limits of seven rows and 343 bytes. Details and Availability returned HTTP 200 at 1,000,000 bytes and HTTP 422 one byte over. Boundary hashes matched the [original native run](../order/native/boundaries/checked.json).

### Environment

Apple M5 Max, 18 logical CPUs, 128 GiB RAM, arm64 macOS 27.2.1. The client and services ran on the host. Docker Engine 29.9.2 had 18 CPUs and 7.75 GiB RAM available to the Linux VM. The machine was shared with other processes and containers. The two suites ran sequentially. The same `postgres:17.10-alpine3.24` image was used throughout, with ID `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. Release builds used .NET SDK 10.0.402, runtime 10.0.13 and Npgsql 10.0.3. The launcher used Python 3.13.12 and Node 26.3.1.

### Evidence

| Study | Inputs and checks | Raw HTTP batches and counters | Plans |
|---|---|---|---|
| [Ordering summary](order/summary.json) | [SDK](order/sdk.json) · [Adapters](order/readers.json) · [Guard](order/guard/checked.json) · [Boundaries](order/boundaries/checked.json) | [Trial 1](order/first/prepared.json) · [Trial 2](order/second/prepared.json) · [Trial 3](order/third/prepared.json) | Source tables in snapshots |
| [Collation summary](partition/summary.json) | [SDK](partition/sdk.json) · [Adapters](partition/readers.json) · [Guard](partition/guard/checked.json) · [Boundaries](partition/boundaries/checked.json) | [Trial 1](partition/first/prepared.json) · [Trial 2](partition/second/prepared.json) · [Trial 3](partition/third/prepared.json) | [Trial 1](partition/first/plans.json) · [Trial 2](partition/second/plans.json) · [Trial 3](partition/third/plans.json) |

### Reproduce

From the eval checkout, verify the saved data without Docker.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/hot/compare_hot.py" "$probe/final/order" --engine native --verify
python3.13 -B "$probe/hot/compare_hot.py" "$probe/final/partition" --engine native --verify
python3.13 -B "$probe/order/test_prepared.py"
```

For fresh trials, [fetch the SDK commits](../README.md#published-sdk-inputs) and supply the toolchain and Docker image above. The [collection code](https://github.com/cohesivesystems/cohesive-evals/tree/4fd4fed37a546a3ce36f75b9d445faee182eafda/cross-layer/order-fulfillment/probes/order-details-http) exports clean SDK trees. Each command builds and verifies one comparison in a fresh temporary directory.

```sh
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --partition
```
