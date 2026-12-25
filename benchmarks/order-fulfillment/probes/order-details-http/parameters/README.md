# Native Order Details with direct parameter binding

The [Npgsql execution study](../npgsql/README.md) uses this reader as its pooled baseline.

**Direct binding saved about 289 allocated bytes per eight-child HTTP request.** Median paired HTTP latency fell 0.5% against the previous SDK, with 22 wins in 36 rounds. The reader remained 4.4% slower than conventional C#. At 512 children the new reader was within 0.5% of C# on both ID patterns. The clearest result is the consistent reduction in allocated bytes. The timing changes were small and trial results varied.

## Binding comparison

[Previous](https://github.com/cohesivesystems/cohesive/commit/5c36bcde1ba4c86125f09eed9f71ecbc61390df6) (`5c36bcde`) built a one-entry dictionary for a typed invocation and retrieved its sole value by key. [Typed binding](https://github.com/cohesivesystems/cohesive/commit/187b3539c7d980f98638ef293b20ba094bde4671) (`187b3539`) passes the observed value straight to the [compiled binder](https://github.com/cohesivesystems/cohesive/blob/187b3539c7d980f98638ef293b20ba094bde4671/src/adapters/Cohesive.Adapters.Postgres/PostgresRelationQueryCompilationContracts.cs) when the query declares the exact scalar key expected by the artifact. Other shapes retain the general binder.

The [reader](https://github.com/cohesivesystems/cohesive/blob/187b3539c7d980f98638ef293b20ba094bde4671/src/adapters/Cohesive.Adapters.Postgres/PostgresQueryRowsReader.cs) retains per-call SQL slots and provider parameters so concurrent calls never share mutable values. The compiler still owns defaults, the value contract and ordering-domain validation. The [regression test](https://github.com/cohesivesystems/cohesive/blob/187b3539c7d980f98638ef293b20ba094bde4671/src/Cohesive.Tests/Postgres/PostgresLocalTransactionTests.cs) compares every bound slot with canonical binding and checks invalid Unicode, embedded NUL, cancellation and a different key.

Both SDK readers used identical SQL, parameter types and the original default partition collation. Every captured plan showed `cohesive_orders_pkey` with both `partition_key = $2` and `order_id = $1` as index conditions. The order scan hit three shared blocks on both sides.

The HTTP tables use the median of 36 batch medians for each reader. Percentages are the median within-round latency ratio minus one. Negative values mean lower latency. Parentheses count rounds won by the first named reader. Each comparison is computed directly from its own pairs.

| Children | C# (µs) | Previous (µs) | Typed binding (µs) | Typed binding vs Previous | Typed binding vs C# | Previous vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 302.8 | 321.3 | 312.9 | −0.5% (22/36) | +4.4% (3/36) | +6.0% (3/36) |
| 512 sequential | 620.7 | 630.5 | 621.0 | −1.5% (21/36) | −0.5% (20/36) | −0.7% (20/36) |
| 512 random hex | 648.6 | 661.6 | 647.9 | −0.9% (22/36) | +0.1% (18/36) | +0.7% (15/36) |

The [earlier 5.1% gap](../fixed-cost/native/README.md) used `5c36bcde` in a different run. Here the same revision measured 6.0% above C#. The direct paired comparison against that revision is the estimate of the binding change. Subtracting the two C# gaps would give a misleading result.

## Stage profiles

The [profiler](../profile_stages.py) measured 32,400 additional eight-child requests in separate Release builds. The six HTTP trials used no stage instrumentation. The [entry probe](typed-entry.patch) places the start timestamp immediately before the new command overload. The [previous SDK probe](../fixed-cost/native/reader.patch) starts in the same place. Both stop after Npgsql binding and before `ExecuteReaderAsync`. This includes command construction, stream setup and provider parameters. The [C# control](../fixed-cost/native/control.patch) times command construction and parameter binding.

[Stage counters](../fixed-cost/native/StageProbe.cs.in) use elapsed stopwatch ticks and allocated bytes on the executing thread. Each paired change compares the means of two 300-call batches within the same round. Decoding spans the read loop, including waits inside it. Ordering includes duplicate checks or the C# DTO sort. JSON includes construction of the UTF-8 buffer. The timers cover only those stages, so they cannot explain all HTTP latency.

Binding time fell 9.5% (0.141 µs), winning 28 of 36 paired rounds. Allocations in that stage fell from 2,312 to 2,024 bytes per request, a 12.5% reduction. The median allocation counts below were identical across the three trials. No timed stage changed thread.

| Stage | C# bytes | Previous bytes | Typed bytes | Time vs previous | Paired Δ µs | Faster rounds | Changes by trial |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Binding | 800 | 2312 | 2024 | −9.5% | −0.141 | 28/36 | −15.4% / −4.3% / −10.1% |
| Decoding | 1240 | 992 | 992 | +2.6% | +0.053 | 16/36 | +5.7% / +3.9% / −3.3% |
| Ordering | 568 | 64 | 64 | +6.1% | +0.018 | 13/36 | +6.7% / +7.9% / +4.6% |
| JSON | 992 | 1352 | 1352 | −0.2% | −0.003 | 19/36 | −3.2% / +6.8% / −0.4% |

The binding stage won 9, 9 and 10 rounds out of 12 across the three trials. It still used 1,224 more bytes per request than C# and took 0.762 µs longer in paired rounds. Decoding took 0.727 µs longer than C#. The remaining HTTP gap was 13.16 µs across paired batch medians. The diagnostic measurements include timer overhead and come from separate processes. The HTTP gap also includes database work, routing, scheduling and response transmission, so the stage differences cannot be added up to explain it.

## Child ordering

The [ordering study](order/sdk.json) compares [tuple sorting](https://github.com/cohesivesystems/cohesive/commit/ac68738e382bec15c1dbdc54b8ed12b1c35f4b43) (`ac68738e`) and [compact sorting](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026) (`631a137a`). Both still force C on the lookup.

| Children | C# (µs) | Tuple (µs) | Compact (µs) | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 308.6 | 412.4 | 419.4 | +1.5% (10/36) | +36.6% (0/36) | +34.3% (0/36) |
| 512 sequential | 642.7 | 727.1 | 703.5 | −3.7% (29/36) | +10.5% (1/36) | +14.1% (2/36) |
| 512 random hex | 657.9 | 774.3 | 745.3 | −1.1% (23/36) | +13.1% (2/36) | +14.7% (0/36) |

On the earlier query with forced `C` collation, compact ordering reduced latency by 3.7% for 512 sequential IDs and 1.1% for 512 random IDs versus tuple sorting. It was 1.5% slower at eight children. C# still led all three cases.

## Variation across trials

Entries follow trial order. The eight-child paired change favored typed binding in all three trials, with a median saving of 1.39 µs across 36 rounds. For random IDs the final trial reversed direction. These samples support a small observed latency change with uncertainty about its size on another machine or run.

### Binding by trial

| Children | Typed binding vs Previous | Typed binding vs C# | Previous vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −1.0% / −0.1% / −1.6% | +4.1% / +3.9% / +5.1% | +6.9% / +4.1% / +6.6% |
| 512 sequential | −1.5% / −0.04% / −5.8% | +0.6% / −0.7% / −0.4% | +1.6% / −1.2% / −2.8% |
| 512 random hex | −2.3% / −0.9% / +5.2% | +0.3% / +0.1% / +1.5% | +0.7% / +0.8% / −0.7% |

### Ordering by trial

| Children | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | +0.9% / +1.6% / +1.7% | +37.1% / +37.1% / +34.1% | +34.3% / +35.7% / +31.3% |
| 512 sequential | −2.9% / −3.9% / −2.8% | +10.3% / +10.5% / +12.0% | +13.1% / +14.9% / +13.3% |
| 512 random hex | +0.1% / −0.6% / −5.0% | +15.8% / +13.0% / +8.7% | +16.4% / +13.4% / +14.8% |

## Service costs

HTTP values are medians of the 12 batch medians per trial. Application CPU and allocated bytes per request are process means for each trial and exclude the PostgreSQL process.

### Binding costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 308 / 286 / 321 | 384 / 362 / 398 | 6,397 / 6,400 / 6,421 |
| 8 sequential | Previous | 329 / 298 / 334 | 402 / 394 / 461 | 9,860 / 9,851 / 9,864 |
| 8 sequential | Typed binding | 330 / 297 / 321 | 424 / 392 / 447 | 9,572 / 9,564 / 9,573 |
| 512 sequential | C# | 655 / 565 / 616 | 821 / 784 / 820 | 129,268 / 129,281 / 129,391 |
| 512 sequential | Previous | 659 / 564 / 630 | 831 / 780 / 785 | 103,246 / 103,289 / 103,223 |
| 512 sequential | Typed binding | 655 / 558 / 634 | 789 / 741 / 781 | 102,964 / 102,982 / 102,951 |
| 512 random hex | C# | 699 / 587 / 649 | 845 / 775 / 882 | 160,716 / 160,659 / 160,661 |
| 512 random hex | Previous | 690 / 591 / 713 | 902 / 816 / 896 | 123,863 / 123,889 / 123,853 |
| 512 random hex | Typed binding | 701 / 583 / 662 | 912 / 793 / 937 | 123,580 / 123,585 / 123,595 |

Across all eight-child batches, the mean allocation fell from 9,858 to 9,570 bytes per request (2.9%). C# averaged 6,406 bytes. CPU averaged 419 µs for Previous and 421 µs for Typed binding, so there was no clear CPU saving at eight children. The 512-child allocation reductions were 287 bytes with sequential IDs and 282 bytes with random IDs.

### Ordering costs

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 315 / 298 / 313 | 379 / 382 / 386 | 6,405 / 6,404 / 6,403 |
| 8 sequential | Tuple | 420 / 408 / 409 | 462 / 430 / 439 | 9,916 / 9,922 / 9,916 |
| 8 sequential | Compact | 425 / 411 / 419 | 425 / 419 / 435 | 9,861 / 9,861 / 9,857 |
| 512 sequential | C# | 657 / 613 / 656 | 860 / 799 / 879 | 129,252 / 129,279 / 129,281 |
| 512 sequential | Tuple | 744 / 706 / 749 | 923 / 860 / 977 | 103,431 / 103,452 / 103,435 |
| 512 sequential | Compact | 724 / 669 / 716 | 914 / 856 / 908 | 103,329 / 103,342 / 103,327 |
| 512 random hex | C# | 663 / 631 / 688 | 816 / 798 / 865 | 160,659 / 160,638 / 160,670 |
| 512 random hex | Tuple | 777 / 718 / 787 | 999 / 904 / 1,011 | 124,026 / 124,027 / 124,024 |
| 512 random hex | Compact | 769 / 704 / 754 | 1,025 / 918 / 990 | 123,923 / 123,930 / 123,913 |

## Measurement and verification

The [launcher](../order/run_native.py) exported published SDK revisions into separate scratch directories for binding and ordering. Each suite used three trials with fresh Kestrel services and PostgreSQL instances. Within a suite, only the PostgreSQL adapter DLL differed between SDK hosts. A single client sent serial requests over persistent HTTP/1.1 connections. This measures warm, single-client latency. Startup, concurrent throughput and cold reads are outside the study.

Each host used one pooled connection and 32 auto-prepare slots with a 12-use threshold. The fixture contained 35,805 shuffled reservations for 4,102 order IDs with a plain B-tree on reservation order ID. Lookup inspection, fixture checks and 3,000 warmups per host preceded sampling. Each trial rotated and reversed reader order across 12 rounds with alternating case order. Each reader served one 300-request batch per case per round. The [client](../../../../../cohesive_evals/order_details/fixture.py) timed through receipt of the full response, then verified status and body bytes against independently checked references.

In each of 18 HTTP sessions the generic plan counter rose from 2,994 to 13,794 and the custom count stayed at five. That is 10,800 executions per session, 97,200 per suite. The [verifier](../../../../../cohesive_evals/order_details/prepared.py) checks the declared lookups, recorded scan sources, parameter types, build hashes and reader identities. The [replay tests](../order/test_prepared.py) compare the binding SQL with the [earlier capture](../column/equality/first/prepared.json), check the plans, and verify the timers against separate binaries on the same data.

Both candidates passed strict projection through 1,025 children. Transaction reads succeeded at eight rows and 344 bytes. Limits of seven rows and 343 bytes rejected the request. Details and Availability returned HTTP 200 at 1,000,000 bytes and HTTP 422 one byte above. The response hashes matched the [original native boundaries](../order/native/boundaries/checked.json).

### Environment

Apple M5 Max, 18 logical CPUs, 128 GiB RAM, arm64 macOS 27.2.1. The client and services ran on the host. Docker Engine 29.9.2 had 18 CPUs and 7.75 GiB RAM available to the Linux VM. The machine was shared with other processes and containers. The two suites ran sequentially. The same `postgres:17.10-alpine3.24` image was used throughout, with ID `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. Release builds used .NET SDK 10.0.402, runtime 10.0.13 and Npgsql 10.0.3. The launcher used Python 3.13.12 and Node 26.3.1.

### Evidence

[Stage summary](stages/profile.json) · [Instrumented adapter hashes](stages/readers.json) · [Trial 1](stages/first/stages.json) · [Trial 2](stages/second/stages.json) · [Trial 3](stages/third/stages.json)

| Study | Inputs and checks | Raw HTTP batches and counters | Plans |
|---|---|---|---|
| [Ordering summary](order/summary.json) | [SDK](order/sdk.json) · [Adapters](order/readers.json) · [Guard](order/guard/checked.json) · [Boundaries](order/boundaries/checked.json) | [Trial 1](order/first/prepared.json) · [Trial 2](order/second/prepared.json) · [Trial 3](order/third/prepared.json) | Source tables in snapshots |
| [Binding summary](binding/summary.json) | [SDK](binding/sdk.json) · [Adapters](binding/readers.json) · [Guard](binding/guard/checked.json) · [Boundaries](binding/boundaries/checked.json) | [Trial 1](binding/first/prepared.json) · [Trial 2](binding/second/prepared.json) · [Trial 3](binding/third/prepared.json) | [Trial 1](binding/first/plans.json) · [Trial 2](binding/second/plans.json) · [Trial 3](binding/third/plans.json) |

### Reproduce

Verify the saved trials offline from the eval checkout.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/parameters"
python3.13 -B "$probe/order/test_prepared.py"
python3.13 -B "$probe/hot/compare_hot.py" "$root/binding" --engine native --verify
python3.13 -B "$probe/hot/compare_hot.py" "$root/order" --engine native --verify
python3.13 -B "$probe/profile_stages.py" "$root/stages"
```

To collect fresh data, [fetch the SDK commits](../README.md#published-sdk-inputs) and install the tools and Docker image above. Run each comparison to completion before starting the next.

```sh
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/binding" --binding
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/order"
python3.13 -B "$probe/profile_stages.py" "$work/stages" --sdk "$COHESIVE_SDK" --study binding
```
