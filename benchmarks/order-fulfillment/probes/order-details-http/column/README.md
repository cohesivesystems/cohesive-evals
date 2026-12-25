# Native Order Details with column equality

The [subsequent decoder study](../fixed-cost/native/README.md) keeps this query and compares two revisions of the buffered reader. The 4.2% gap below belongs to `8fd5bc5c` in the column comparison.

**Column equality reduced eight-child latency by 18.7% and won all 36 rounds against forced `C`.** The gap to conventional C# narrowed from 27.6% to 4.2% without a schema change. At 512 children the remaining gaps were 1.0% for sequential IDs and 1.9% for random IDs.

The [query change](https://github.com/cohesivesystems/cohesive/pull/686) leaves partition DDL alone. Schema preparation checks that mapped text columns have deterministic collations. Direct comparisons with parameters or literals can then use the column's own equality rules. Joins retain an explicit common collation. Ordering still requires separate evidence.

All **194,400 timed responses** matched the expected status and body. The two comparisons ran separately with fresh conventional C# controls. Each HTTP time is the median of 36 batch medians. Percentages are medians of ratios within the same round, so dividing the displayed times can yield a different number. Negative means faster. Parentheses count rounds won by the first reader. Each set of 12 rounds shares a host set.

## Column equality

The [lookup study](equality/sdk.json) compares [forced C](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026) (`631a137a`) and [column equality](https://github.com/cohesivesystems/cohesive/commit/8fd5bc5c0fce46bb4331e0e008d0c3ae11f74246) (`8fd5bc5c`). Both readers use compact ordering. In each trial the PostgreSQL catalog showed database-default partition keys on orders, reservations and inventory for both readers. The order ID remains explicitly collated as `C`.

| Children | C# (µs) | Forced C (µs) | Column (µs) | Column vs Forced C | Column vs C# | Forced C vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 372.5 | 465.5 | 385.9 | −18.7% (36/36) | +4.2% (7/36) | +27.6% (0/36) |
| 512 sequential | 819.0 | 855.8 | 821.6 | −6.7% (28/36) | +1.0% (16/36) | +6.4% (11/36) |
| 512 random hex | 831.3 | 937.1 | 869.0 | −8.2% (29/36) | +1.9% (13/36) | +9.4% (3/36) |

In all three trials, the forced comparison scanned 4,103 orders and discarded 4,102. Column equality used `cohesive_orders_pkey` with `partition_key = $2` and `order_id = $1`. Shared block hits on the order scan fell from 31 to three, matching the C# lookup.

The query change reduced paired latency in every trial for all three cases. The 512-child sequential comparison with C# varied from 5.0% faster to 5.3% slower. With random IDs, all three trial medians favored C#.

The [previous schema study](../final/README.md#partition-collation) changed partition DDL at `5067a665` and measured a 5.7% eight-child gap to C#. That comparison ran separately. Its timings do not establish which fix is faster head to head. This study isolates the query change on the original schema.

## Child ordering

The [ordering study](order/sdk.json) compares [tuple sorting](https://github.com/cohesivesystems/cohesive/commit/ac68738e382bec15c1dbdc54b8ed12b1c35f4b43) (`ac68738e`) and [compact sorting](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026) (`631a137a`). Both still force C on the lookup.

| Children | C# (µs) | Tuple (µs) | Compact (µs) | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 301.2 | 406.0 | 410.7 | +1.1% (14/36) | +36.6% (0/36) | +34.9% (1/36) |
| 512 sequential | 607.7 | 710.9 | 677.8 | −3.7% (31/36) | +9.8% (5/36) | +13.1% (5/36) |
| 512 random hex | 651.0 | 742.3 | 722.3 | −2.0% (21/36) | +12.0% (2/36) | +14.4% (3/36) |

At 512 children, compact ordering reduced paired latency in all three trials, by 3.7% overall for sequential IDs and 2.0% for random IDs. C# remained faster. The compact strategy starts at 32 children, so both readers used tuple sorting in the eight-child control.

## Variation across trials

Each cell gives paired latency changes in trials 1, 2 and 3. Each trial has 12 matched rounds per case.

### Column equality by trial

| Children | Column vs Forced C | Column vs C# | Forced C vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −17.2% / −21.0% / −18.0% | +3.2% / +3.2% / +6.7% | +26.1% / +27.1% / +29.9% |
| 512 sequential | −9.8% / −6.2% / −1.8% | −5.0% / +0.9% / +5.3% | +7.4% / +2.4% / +8.7% |
| 512 random hex | −9.3% / −2.9% / −9.4% | +1.3% / +7.3% / +0.4% | +9.4% / +7.3% / +9.9% |

### Ordering by trial

| Children | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −0.7% / +1.6% / +2.8% | +36.7% / +35.6% / +38.4% | +37.6% / +32.6% / +36.1% |
| 512 sequential | −3.4% / −3.7% / −3.0% | +8.4% / +9.1% / +10.4% | +12.5% / +13.5% / +13.8% |
| 512 random hex | −2.5% / −1.8% / −2.4% | +10.3% / +11.8% / +13.0% | +14.0% / +14.4% / +14.6% |

## Service costs

The HTTP column shows the median of each trial’s batch medians. CPU and managed allocation measurements are per-request means from process counters around each batch. They include background service work and exclude the client and PostgreSQL.

### Column equality costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 474 / 359 / 371 | 471 / 434 / 430 | 6,407 / 6,408 / 6,408 |
| 8 sequential | Forced C | 574 / 461 / 470 | 540 / 462 / 469 | 9,853 / 9,857 / 9,860 |
| 8 sequential | Column | 490 / 358 / 399 | 514 / 452 / 475 | 9,854 / 9,855 / 9,856 |
| 512 sequential | C# | 939 / 773 / 807 | 973 / 963 / 956 | 129,206 / 129,254 / 129,338 |
| 512 sequential | Forced C | 1,030 / 791 / 882 | 1,045 / 980 / 1,030 | 103,265 / 103,271 / 103,262 |
| 512 sequential | Column | 898 / 735 / 849 | 966 / 961 / 955 | 103,146 / 103,141 / 103,134 |
| 512 random hex | C# | 955 / 767 / 861 | 1,049 / 881 / 949 | 160,665 / 160,607 / 160,618 |
| 512 random hex | Forced C | 1,046 / 832 / 952 | 1,130 / 1,044 / 1,117 | 123,842 / 123,877 / 123,848 |
| 512 random hex | Column | 990 / 786 / 877 | 1,067 / 995 / 1,077 | 123,759 / 123,765 / 123,760 |

At 512 children, the new reader allocated about 20% less than C# for sequential IDs and 23% less for random IDs. Both Cohesive readers already had similar allocations. For sequential IDs, average service CPU per request was 961 µs versus 964 µs for C#. For random IDs it was 1,046 µs versus 960 µs.

### Ordering costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 313 / 296 / 299 | 391 / 378 / 366 | 6,431 / 6,405 / 6,399 |
| 8 sequential | Tuple | 454 / 402 / 405 | 480 / 402 / 423 | 9,914 / 9,917 / 9,917 |
| 8 sequential | Compact | 412 / 404 / 414 | 460 / 420 / 436 | 9,869 / 9,860 / 9,865 |
| 512 sequential | C# | 687 / 603 / 609 | 854 / 778 / 812 | 129,314 / 129,273 / 129,267 |
| 512 sequential | Tuple | 728 / 677 / 711 | 943 / 874 / 880 | 103,425 / 103,462 / 103,455 |
| 512 sequential | Compact | 750 / 658 / 679 | 924 / 822 / 877 | 103,290 / 103,345 / 103,336 |
| 512 random hex | C# | 692 / 636 / 640 | 880 / 824 / 860 | 160,786 / 160,664 / 160,631 |
| 512 random hex | Tuple | 784 / 728 / 739 | 1,004 / 918 / 967 | 124,028 / 124,041 / 124,033 |
| 512 random hex | Compact | 755 / 700 / 719 | 981 / 986 / 961 | 123,885 / 123,930 / 123,923 |

## Measurement and verification

The [native launcher](../order/run_native.py) ran the ordering suite first, then built and ran the column equality suite in a separate directory. Each comparison had three trials, each with three fresh .NET Kestrel services, three disposable PostgreSQL instances and a persistent HTTP/1.1 connection per service. The same shuffled fixture had 35,805 reservations and 4,102 distinct reservation order IDs. All services used a plain B-tree on the reservation order ID. The Npgsql pool had one connection per service, 32 auto-prepare slots and a 12-use threshold.

Startup, fixture checks, 3,000 warmup requests per host and plan inspection were outside the timed batches. Each trial used 12 rounds with rotating and reversing reader order and alternating case order. Each reader served 300 serial requests per case per round. The [client](../../../../../cohesive_evals/order_details/fixture.py) stopped the timer after receiving the full response, then compared status and body bytes to shared references validated against independently constructed objects. These numbers describe warm, single-client reads. Concurrent throughput and cold-start performance remain unmeasured.

The [lookup probe](../hot/LookupProbe.cs.in) recorded a verbose plan and the SDK's table bindings before sampling. The control statements and all parameter types matched the earlier [protocol validation](../order/validation/first/prepared.json). The equality candidate’s expected SQL was derived from that capture by removing only the explicit collations on the two filter operands and their parameters. Both SQL digests were fixed before the first equality trial. The [verifier](../../../../../cohesive_evals/order_details/prepared.py) checks that only the PostgreSQL adapter differs between the two Cohesive builds in each experiment. The compact revision was built separately for the two suites. The two DLLs embed different build paths and have distinct hashes, recorded in the adapter manifests. The equality study also ran `EXPLAIN ANALYZE EXECUTE` on the eight-child lookup after the final counter snapshot.

Across the 18 sessions, the generic plan counter rose from 2,994 to 13,794 and the custom count stayed at five. That accounts for 10,800 prepared executions per session, 97,200 per comparison. The [replay test](../order/test_prepared.py) recomputes both summaries and checks the fixture, image, SQL, parameter types, boundary responses and recorded scans.

Both candidates passed the untimed strict projection guard through 1,025 children. Transaction reads succeeded at eight rows and 344 bytes. The guard rejected limits of seven rows and 343 bytes. Details and Availability returned HTTP 200 at 1,000,000 bytes and HTTP 422 one byte over. Boundary hashes matched the [original native run](../order/native/boundaries/checked.json).

### Environment

Apple M5 Max, 18 logical CPUs, 128 GiB RAM, arm64 macOS 27.2.1. The client and services ran on the host. Docker Engine 29.9.2 had 18 CPUs and 7.75 GiB RAM available to the Linux VM. The machine was shared with other processes and containers. The two suites ran sequentially. The same `postgres:17.10-alpine3.24` image was used throughout, with ID `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. Release builds used .NET SDK 10.0.402, runtime 10.0.13 and Npgsql 10.0.3. The launcher used Python 3.13.12 and Node 26.3.1.

### Evidence

| Study | Inputs and checks | Raw HTTP batches and counters | Plans |
|---|---|---|---|
| [Ordering summary](order/summary.json) | [SDK](order/sdk.json) · [Adapters](order/readers.json) · [Guard](order/guard/checked.json) · [Boundaries](order/boundaries/checked.json) | [Trial 1](order/first/prepared.json) · [Trial 2](order/second/prepared.json) · [Trial 3](order/third/prepared.json) | Source tables in snapshots |
| [Equality summary](equality/summary.json) | [SDK](equality/sdk.json) · [Adapters](equality/readers.json) · [Guard](equality/guard/checked.json) · [Boundaries](equality/boundaries/checked.json) | [Trial 1](equality/first/prepared.json) · [Trial 2](equality/second/prepared.json) · [Trial 3](equality/third/prepared.json) | [Trial 1](equality/first/plans.json) · [Trial 2](equality/second/plans.json) · [Trial 3](equality/third/plans.json) |

### Reproduce

From the eval checkout, verify the saved data without Docker.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/hot/compare_hot.py" "$probe/column/order" --engine native --verify
python3.13 -B "$probe/hot/compare_hot.py" "$probe/column/equality" --engine native --verify
python3.13 -B "$probe/order/test_prepared.py"
```

For fresh trials, [fetch the SDK commits](../README.md#published-sdk-inputs) and supply the toolchain and Docker image above. The launcher exports clean SDK trees. Each command builds and verifies one comparison in a fresh temporary directory.

```sh
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --equality
```
