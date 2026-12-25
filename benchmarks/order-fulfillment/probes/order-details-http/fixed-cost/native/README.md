# Native Order Details stage costs and buffered decoding

The [subsequent binding study](../../parameters/README.md) retains this decoder and compares `5c36bcde` with `187b3539`.

**Eight-child row decoding took 8.1% less time in paired profiles, a median saving of 0.38 µs. The native HTTP benchmark showed no speedup.** The new reader took 1.3% longer than its predecessor and 5.1% longer than conventional C# at eight children. At 512 children, latency rose 0.8% for sequential IDs and 2.5% for random IDs relative to the previous SDK. Trial results varied in both directions.

The [earlier 4.2% gap](../../column/README.md) came from a different run on `8fd5bc5c`. In this run the same revision measured 5.8% above C#. Compare the SDKs within the same rounds. Subtracting their separate gaps to C# gives a different answer.

## Eight-child profile

An [initial run](before.json) compared conventional C# with [column equality](https://github.com/cohesivesystems/cohesive/commit/8fd5bc5c0fce46bb4331e0e008d0c3ae11f74246) on 7,200 checked requests. Row decoding had the largest paired time difference. Binding had the largest allocation difference. Each time is the median of 12 batch means. The difference is the median of the 12 within-round differences.

| Stage | C# µs | Previous µs | Paired difference µs | C# bytes | Previous bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Command and parameter binding | 0.395 | 1.770 | +1.254 | 800 | 2,312 |
| Read and decode rows | 1.257 | 2.898 | +1.636 | 1,240 | 992 |
| Order and finish children | 0.408 | 0.351 | −0.007 | 568 | 64 |
| Construct JSON | 1.513 | 1.711 | +0.190 | 992 | 1,352 |

The [change in Cohesive #686](https://github.com/cohesivesystems/cohesive/commit/5c36bcde1ba4c86125f09eed9f71ecbc61390df6) pairs each null check with a typed read in wire order. The compiled decoder puts the value in the correct tuple field even when the field order differs. Nulls and invalid keys return to the normal decoder before changing the result or charging the budget. Already buffered callbacks complete synchronously. Sequential reads retain asynchronous I/O.

[Three follow-up profiles](profile.json) compared the new decoder with the previous SDK and C# on another 32,400 checked requests. Each round supplied one 300-request batch mean per reader. Changes below are medians of paired ratios and differences. Allocation counts for the two SDKs were identical at all four stages.

| Stage | Buffered vs previous | Faster rounds | Paired difference µs | Buffered vs previous by trial |
| --- | ---: | ---: | ---: | ---: |
| Binding | +4.5% | 16/36 | +0.155 | +7.0% / −11.8% / +24.8% |
| Decoding | −8.1% | 22/36 | −0.376 | −8.1% / −24.7% / +15.6% |
| Ordering | +3.6% | 13/36 | +0.015 | +5.7% / −2.5% / +21.1% |
| JSON | +4.5% | 15/36 | +0.208 | +14.0% / −8.6% / +41.0% |

Decoding won 8, 11 and 3 rounds out of 12 in successive trials. The third trial reversed direction. The unchanged binding and JSON stages also varied. The observed decoder saving was small compared with a full HTTP request. These profiles cannot account for the entire gap to C# or establish a repeatable end-to-end benefit. Binding still uses 1,512 additional bytes per call compared with C#.

### What the timers measure

- [Binding](reader.patch) starts before parameter collection and includes command construction, projection state setup and Npgsql binding up to `ExecuteReaderAsync`. The [C# control](control.patch) starts at command construction.
- Decoding runs from the return of `ExecuteReaderAsync` through the last `ReadAsync`. It includes materialization and any waits inside the loop. This measures elapsed time. Database execution before the reader returns, reader disposal, HTTP routing and response transmission are outside these timers.
- Ordering includes the SDK's duplicate checks or the control’s sorted DTO construction. JSON includes buffer creation and projection for the SDK or UTF-8 serialization for C#.
- The [counters](StageProbe.cs.in) use stopwatch ticks and per-thread allocated bytes. The [snapshot endpoint](snapshot.patch) resets them between batches. No measured stage changed thread. Instrumentation has its own cost. These measurements describe a fixed eight-child fixture. The row and JSON costs depend on payload size.

## Native HTTP results

The [decoder comparison](buffered/sdk.json) pairs Previous (`8fd5bc5c`) and Buffered (`5c36bcde`). Both used the same SQL and parameter types, with the original default partition collation. In all three post-run plans, both SDKs used `cohesive_orders_pkey` with `partition_key = $2` and `order_id = $1` as index conditions. The order scan hit three shared blocks on each side.

Absolute times for each reader are medians of 36 batch medians. Percentages are median ratios of paired batch medians minus one. Negative values mean lower latency. Parentheses count faster rounds for the first named reader. These results cover warm single-client reads only.

| Children | C# (µs) | Previous (µs) | Buffered (µs) | Buffered vs Previous | Buffered vs C# | Previous vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 425.2 | 460.5 | 470.3 | +1.3% (16/36) | +5.1% (11/36) | +5.8% (10/36) |
| 512 sequential | 978.7 | 961.8 | 1000.6 | +0.8% (17/36) | +3.8% (15/36) | +0.5% (17/36) |
| 512 random hex | 1023.0 | 979.8 | 1033.5 | +2.5% (15/36) | +2.9% (14/36) | +0.9% (18/36) |

## Child ordering

The [ordering study](order/sdk.json) compares [tuple sorting](https://github.com/cohesivesystems/cohesive/commit/ac68738e382bec15c1dbdc54b8ed12b1c35f4b43) (`ac68738e`) and [compact sorting](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026) (`631a137a`). Both still force C on the lookup.

| Children | C# (µs) | Tuple (µs) | Compact (µs) | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 341.3 | 448.8 | 437.4 | +1.2% (17/36) | +31.8% (0/36) | +31.6% (0/36) |
| 512 sequential | 733.4 | 836.5 | 815.4 | −2.6% (25/36) | +12.4% (5/36) | +13.8% (6/36) |
| 512 random hex | 787.5 | 865.0 | 865.0 | −1.2% (21/36) | +11.3% (8/36) | +11.0% (7/36) |

On the earlier forced-collation query, compact ordering cut 512-child latency by 2.6% for sequential IDs and 1.2% for random IDs versus tuple sorting. C# remained faster in all three cases.

## Variation across trials

The three entries in each cell follow trial order. The eight-child HTTP comparison with C# changed sign between trials. The 512 random-ID comparison with the previous SDK reached +18.3% in trial three.

### Buffered decoding by trial

| Children | Buffered vs Previous | Buffered vs C# | Previous vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | +4.9% / −1.4% / +1.3% | −7.3% / +14.8% / +3.7% | −2.5% / +12.4% / +4.3% |
| 512 sequential | −3.3% / +0.9% / +2.0% | +0.5% / +2.1% / +3.9% | +3.2% / −2.0% / +2.4% |
| 512 random hex | +5.6% / −0.8% / +18.3% | +9.2% / −3.4% / +4.5% | +5.2% / +0.2% / −6.1% |

### Ordering by trial

| Children | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | +1.4% / +4.8% / −11.6% | +36.8% / +33.6% / +25.5% | +32.4% / +27.2% / +38.0% |
| 512 sequential | −0.9% / −5.7% / −3.4% | +11.6% / +12.2% / +14.3% | +12.3% / +14.6% / +17.2% |
| 512 random hex | −0.8% / −1.1% / −2.4% | +12.9% / +10.9% / +8.5% | +13.0% / +11.8% / +2.6% |

## Service costs

HTTP time is the median of the 12 batch medians in each trial. Application process CPU and managed allocations are means per request for the same trial. These values exclude the PostgreSQL process.

### Buffered decoding costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 696 / 351 / 391 | 574 / 468 / 472 | 6,414 / 6,405 / 6,406 |
| 8 sequential | Previous | 700 / 382 / 366 | 621 / 518 / 503 | 9,862 / 9,858 / 9,854 |
| 8 sequential | Buffered | 572 / 426 / 390 | 621 / 519 / 539 | 9,859 / 9,856 / 9,856 |
| 512 sequential | C# | 1,164 / 856 / 756 | 1,170 / 1,052 / 1,014 | 129,216 / 129,204 / 129,229 |
| 512 sequential | Previous | 1,193 / 799 / 830 | 1,145 / 1,015 / 1,010 | 103,104 / 103,141 / 103,131 |
| 512 sequential | Buffered | 1,173 / 915 / 872 | 1,123 / 1,041 / 992 | 103,145 / 103,162 / 103,184 |
| 512 random hex | C# | 1,118 / 936 / 925 | 1,118 / 1,032 / 1,040 | 160,592 / 160,610 / 160,603 |
| 512 random hex | Previous | 1,161 / 937 / 879 | 1,235 / 1,106 / 1,078 | 123,732 / 123,746 / 123,769 |
| 512 random hex | Buffered | 1,247 / 887 / 973 | 1,247 / 1,086 / 1,132 | 123,768 / 123,815 / 123,790 |

At eight children the previous and new SDK readers allocated about 9.86 KB per request, compared with 6.41 KB for C#. At 512 children both SDK readers allocated about 20% less than C# with sequential IDs and 23% less with random IDs.

### Ordering costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 313 / 329 / 349 | 391 / 415 / 439 | 6,410 / 6,406 / 6,410 |
| 8 sequential | Tuple | 422 / 421 / 506 | 466 / 457 / 569 | 9,913 / 9,919 / 9,916 |
| 8 sequential | Compact | 423 / 452 / 481 | 465 / 498 / 494 | 9,861 / 9,855 / 9,861 |
| 512 sequential | C# | 701 / 704 / 804 | 934 / 954 / 1,009 | 129,227 / 129,268 / 129,222 |
| 512 sequential | Tuple | 782 / 837 / 938 | 965 / 1,012 / 1,125 | 103,418 / 103,424 / 103,386 |
| 512 sequential | Compact | 778 / 750 / 904 | 997 / 939 / 1,117 | 103,286 / 103,315 / 103,262 |
| 512 random hex | C# | 710 / 748 / 820 | 889 / 905 / 1,060 | 160,674 / 160,681 / 160,638 |
| 512 random hex | Tuple | 802 / 865 / 957 | 1,049 / 1,052 / 1,193 | 124,009 / 124,021 / 123,996 |
| 512 random hex | Compact | 801 / 839 / 930 | 1,040 / 1,021 / 1,155 | 123,889 / 123,909 / 123,853 |

## Measurement and verification

The [launcher](../../order/run_native.py) ran each HTTP comparison in its own directory, exporting clean, published SDK commits. Within each comparison the Cohesive services differed only in the PostgreSQL adapter DLL. The [stage profiler](../../profile_stages.py) built separate disposable hosts. The HTTP trials used no stage timers.

Each trial started fresh Kestrel hosts with a PostgreSQL instance and persistent HTTP/1.1 connection per reader. The shuffled fixture included 35,805 reservations for 4,102 order IDs and a plain B-tree on reservation order ID. Npgsql used one pooled connection per host and 32 auto-prepare slots with a 12-use threshold. Startup, fixture checks, 3,000 warmups per host and lookup inspection were outside timed rounds. The [client](../../../../../../cohesive_evals/order_details/fixture.py) read the entire response before stopping the clock, then checked status and body bytes against references validated independently.

Each HTTP suite ran three trials of 12 rounds, rotating and reversing reader order and alternating case order. Each reader handled 300 serial requests per case per round. The generic plan counter rose from 2,994 to 13,794 with five custom plans throughout each session. That accounts for 10,800 calls per session and 97,200 per suite. The [replay tests](../../order/test_prepared.py) check the fixture, image, SQL, parameter types, plans, counter deltas, guard and response boundaries. The [verifier](../../../../../../cohesive_evals/order_details/prepared.py) checks the recorded source tables and adapter identities.

Both candidates passed the untimed strict projection guard through 1,025 children. Transaction reads succeeded at eight rows and 344 bytes. The guard rejected limits of seven rows and 343 bytes. Details and Availability returned HTTP 200 at 1,000,000 bytes and HTTP 422 one byte over. Boundary hashes matched the [original native run](../../order/native/boundaries/checked.json).

### Environment

Apple M5 Max, 18 logical CPUs, 128 GiB RAM, arm64 macOS 27.2.1. The client and services ran on the host. Docker Engine 29.9.2 had 18 CPUs and 7.75 GiB RAM available to the Linux VM. The machine was shared with other processes and containers. The two suites ran sequentially. The same `postgres:17.10-alpine3.24` image was used throughout, with ID `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. Release builds used .NET SDK 10.0.402, runtime 10.0.13 and Npgsql 10.0.3. The launcher used Python 3.13.12 and Node 26.3.1.

### Evidence

[Stage summary](profile.json) · [Instrumented adapters](readers.json) · [Initial diagnostic](before.json) · [Paired trial 1](first/stages.json) · [Trial 2](second/stages.json) · [Trial 3](third/stages.json)

| Study | Inputs and checks | Raw HTTP batches and counters | Plans |
|---|---|---|---|
| [Ordering summary](order/summary.json) | [SDK](order/sdk.json) · [Adapters](order/readers.json) · [Guard](order/guard/checked.json) · [Boundaries](order/boundaries/checked.json) | [Trial 1](order/first/prepared.json) · [Trial 2](order/second/prepared.json) · [Trial 3](order/third/prepared.json) | Source tables in snapshots |
| [Decoder summary](buffered/summary.json) | [SDK](buffered/sdk.json) · [Adapters](buffered/readers.json) · [Guard](buffered/guard/checked.json) · [Boundaries](buffered/boundaries/checked.json) | [Trial 1](buffered/first/prepared.json) · [Trial 2](buffered/second/prepared.json) · [Trial 3](buffered/third/prepared.json) | [Trial 1](buffered/first/plans.json) · [Trial 2](buffered/second/plans.json) · [Trial 3](buffered/third/plans.json) |

### Reproduce

From the eval checkout, verify the saved trials and stage counters offline.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/fixed-cost/native"
python3.13 -B "$probe/order/test_prepared.py"
python3.13 -B "$probe/profile_stages.py" "$root/before.json"
python3.13 -B "$probe/profile_stages.py" "$root"
python3.13 -B "$probe/hot/compare_hot.py" "$root/buffered" --engine native --verify
python3.13 -B "$probe/hot/compare_hot.py" "$root/order" --engine native --verify
```

For a fresh collection, [fetch the SDK commits](../../README.md#published-sdk-inputs) and install the toolchain and Docker image above. Run the following commands sequentially. The initial two-reader run writes `before/first/stages.json`, archived here as `before.json`. The paired run writes one file per trial.

```sh
work="$(mktemp -d)"
python3.13 -B "$probe/profile_stages.py" "$work/before" --sdk "$COHESIVE_SDK" --study equality
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/buffered" --buffered
python3.13 -B "$probe/profile_stages.py" "$work/paired" --sdk "$COHESIVE_SDK" --study buffered
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/order"
```
