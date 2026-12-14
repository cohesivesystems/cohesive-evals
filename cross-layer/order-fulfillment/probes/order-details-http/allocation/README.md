# Native Order Details allocations and concurrency

## Capped client follow-up

**Linux at 24,000 requests/s reproduced the regression.** The final reader’s paired HTTP p99 was 4.6% worse than scoped at 23,972 versus 23,967 reads/s. The Mac often missed that cap. At 18,000/s both clients sustained the target within 2% in every batch. Final was 2.4% better on Linux and 0.8% worse on Mac. The fresh uncapped Linux result reversed the earlier regression, so throughput alone cannot explain it. See the [rate checks and stage timings](principal/stalls/paced/README.md).

## Client placement and scheduling

**At 32 clients, the final reader’s paired p99 was 3.8% worse than the scoped control on Linux loopback.** All 154 final-reader requests over 10 ms fell in two batches and overlapped gaps in an independent Linux sampler. Moving the client to macOS on the same machine reversed the paired result (5.5% better) but more than halved throughput. These instrumented runs show no reliable p99 improvement. See the [six trials and scheduling evidence](principal/stalls/scheduler/README.md).

## Tail latency at 32 clients

**The 51 ms stall did not recur in three fresh trials.** At 32 clients, pooled p99 was 1.216 ms for the scoped control and 1.130 ms for the final reader. Across all five earlier attempts, including two with invalid allocation counters, pooled p99 went the other way, from 2.918 to 3.502 ms. The tail is sensitive to bursts. The allocation result is more consistent. See the [counter exclusions, repeat and shared stalls](principal/stalls/README.md).

## Anonymous claims and ambient flow at 32 clients

**The allocation gap to C# narrowed from 7.2% to 3.4% in this rerun.** Deferring unused anonymous claims saved 2.5% against the scoped reader in 36 of 36 paired rounds. Keeping the built-in ambient token in the async frame saved another 0.9% against deferred claims alone in 29 of 36 rounds. Together they cut allocations 3.6% and won all 36 rounds. See the [four-host comparison](principal/README.md) for timing variability, two excluded counter reversals and the allocation profiles. The benefit applies to a fixed-identity request that leaves its anonymous user unread.

## Request-scoped operation context at 32 clients

**Direct request-scope binding cut allocations 3.2%** against the previous leased reader, winning 34 of 36 paired rounds. The allocation gap to C# narrowed from 9.9% to 6.5% in this run. Throughput rose 3.9%. Paired p99 was essentially flat (+0.4%, 18 of 36 wins). See the [registration control and allocation profiles](scope/README.md).

## Reusing commands at 32 clients

Reusing the command cut allocated bytes per request by **11.1%** in the paired comparison and used fewer bytes in 36 of 36 rounds. The allocation gap to C# fell from **24.9% to 11.2%** in this rerun. Paired throughput was 2.2% lower (16/36 wins) and p99 was 6.3% lower (23/36 wins) against fresh commands. See the [native comparison, allocation profiles and controls](rebind/README.md).

## Fixed request identity at 32 clients

The final fixed-identity change used **3.3% fewer allocated bytes per request** than the original lease, winning 36 of 36 paired rounds. The paired allocation gap to C# went from 29.1% to 25.2%. See the [native comparison and allocation stacks](context/README.md).

## Earlier JSON writer study

The [32-client follow-up](../tail/README.md) replays the original p99 calculation, traces request stages and measures async state reuse.

**Small Order Details reads allocated about 568 fewer bytes each, but both serial comparisons were slower.** Eight-child HTTP latency rose 9.3% against the previous SDK in the first three trials and 2.4% in three more with reversed startup. Across 1, 8, 32 and 64 clients the new reader used 5.1–6.2% fewer bytes per request and delivered 0.4–2.1% lower paired throughput.

**Recommendation.** Stop tuning the JSON writer for latency. The allocation reduction is consistent. It comes with an extra copy, 4 KiB retained per prepared plan, and a possible latency regression. Keep this change separate for review before merging it as a default. For latency-sensitive workloads, the previous SDK remains the safer choice pending a longer controlled run. The next place to investigate is the 32-client tail, with request-level waits and scheduling measured alongside GC.

## Where the bytes went

The [discovery traces](discovery/summary.json) used the two pooled builds from the [previous native study](../npgsql/execution/first/prepared.json). They showed about 9,145 bytes per request on Cohesive and 6,404 on C#. The largest individual SDK allocation site was the byte array allocated during `PostgresNestedProjection.CreateJsonPlan` completion. The old capacity formula reserved `256 + 8 × 96 = 1,024` payload bytes for a 621-byte response.

| Sampled allocation type | C# B/request | Previous B/request | Where it appeared |
| --- | ---: | ---: | --- |
| Byte arrays | 555 | 1,039 | [C# order handler](discovery/conventional.json) and [SDK JSON completion](discovery/inline.json) |
| Async state machine boxes | 1,208 | 1,790 | Multiple sites including provider execution and the SDK reader |
| Strings | 1,070 | 1,053 | Provider getters, row decoding and HTTP infrastructure |
| Npgsql parameters | 173 | 355 | C# binds one key and Cohesive binds the order and partition keys |

These are rounded samples. The [analyzer](../cpu/Stacks/AllocationStacks.cs) attributes each allocation tick to its type and nearest visible SDK, application, provider or ASP.NET frame. A tick represents roughly 100 KiB of traffic and can land on another object. Inlining and async continuations also affect the reported frame. The broader async category spans multiple state machines. The table is partial and cannot be summed to recover the exact gap. C# also allocates child DTOs and arrays that the SDK avoids.

The [SDK change](https://github.com/cohesivesystems/cohesive/commit/e168de6084d35595d0f70d8c4308483aa16abd0c) lets each prepared JSON plan retain a single 4 KiB buffer and writer. The successful small-response path copies exactly the written bytes, resets the writer and clears the buffer before reuse. The returned body remains valid across calls. Concurrent serializers that find the slot occupied and large projected responses use independent buffers. An unexpectedly large escaped value transfers its buffer to the caller. This trades a bounded amount of retained memory and a small copy for fewer allocations per read.

### Isolated JSON completion

The [completion probe](../order/Finish/Program.cs) fed the same shuffled values to both adapter DLLs and measured synchronous ordering, duplicate checks and JSON writing after row ingestion. It checked each result against independent Web JSON serialization. Each of four processes ran 24 warmup batches followed by 12 measured batches of 300 calls per case. The order was Previous, Scratch, Scratch, Previous. The [summary](serial/finish-summary.json) uses the median of batch means within a process and the median across the two processes per reader.

| Children | Previous µs | Scratch µs | Previous B | Scratch B |
| --- | ---: | ---: | ---: | ---: |
| 8 sequential | 2.198 | 2.183 | 1,416 | 848 |
| 512 sequential | 26.211 | 25.621 | 49,736 | 49,736 |
| 512 random hex | 27.962 | 27.686 | 49,736 | 49,736 |

Thread-local allocation counters establish a **568-byte saving (40.1%)** in the small completion step. Its timing changed by only 0.015 µs. The two wide cases bypassed reuse. Their small timing differences are a useful indication of measurement variation.

### Matched application profiles

The [repeat traces](serial/traces/summary.json) used the same three binaries as the serial and concurrent trials. Each of the original two and repeat three profiles measured 24,000 verified eight-child reads between EventPipe markers. No timed latency comparisons used tracing. Only aggregate types, sites, weights and host metadata are published. The replay checks sample coverage against the independent process allocation counters.

| Reader | Allocation ticks | Estimated byte arrays B/request | Process B/request |
| --- | ---: | ---: | ---: |
| C# | 1,441 | 724 | 6,401 |
| Previous | 2,064 | 1,030 | 9,149 |
| Scratch | 1,931 | 688 | 8,575 |

The byte-array estimates vary between profiles. Use the process totals for the overall difference and the isolated counters for the exact writer saving. The new reader still allocated about 2.1 KiB more per request than C#.

## How to read the comparisons

The [registry](../../../../../cohesive_evals/order_details/experiments.py) pins [Previous](https://github.com/cohesivesystems/cohesive/commit/9f17eda8b7f7ad34f2f4038aab6024194f8af226) and [Scratch](https://github.com/cohesivesystems/cohesive/commit/e168de6084d35595d0f70d8c4308483aa16abd0c). Both are normal pooled readers, using the same inlined two-parameter SQL, public DTO, schema, indexes and provider. Only the PostgreSQL adapter DLL differs between SDK hosts. Conventional C# uses its own reader and the same response contract. The opt-in session API was unused.

Absolute values are medians across batches. Each relative change is the median of within-round ratios minus one. Counts in parentheses are wins. Lower latency and fewer bytes are better. Higher throughput is better. Absolute medians need not preserve the ordering of paired results. No samples were removed. No comparison here establishes a production throughput limit.

## Native serial HTTP

Three fresh trials in each startup order ran one HTTP client per service with a one-connector pool. Each service received 3,000 warmup requests before 12 rounds of alternating case order and rotated, reversed reader order. Every 300-response batch verified statuses and bodies outside the latency timer. Each host's generic prepared executions increased from 2,994 to 13,794 and the custom count remained at five. That covers 97,200 measured responses per study, **194,400 in total**.

The PostgreSQL fixture contains 35,805 shuffled reservations for 4,102 order IDs. Both SDK readers used `cohesive_orders_pkey` with equality on partition and order ID under the existing column collation. See the [plans](serial/first/plans.json), [strict projection and transaction checks](serial/guard/checked.json) and [response boundaries](serial/boundaries/checked.json). The second run reused those binaries and boundary checks with new services and databases.

### Original startup order

The launcher started C#, Previous, then Scratch. This was the first measurement after the change.

| Children | C# (µs) | Previous (µs) | Scratch (µs) | Scratch vs Previous | Scratch vs C# | Previous vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 379.5 | 385.8 | 421.3 | +9.3% (12/36) | +9.7% (11/36) | +0.9% (17/36) |
| 512 sequential | 872.8 | 832.5 | 836.2 | −0.8% (19/36) | +0.6% (18/36) | −4.0% (23/36) |
| 512 random hex | 888.9 | 837.5 | 824.1 | +0.1% (17/36) | −1.8% (21/36) | −4.0% (21/36) |

<details>
<summary>Paired changes, latency, application CPU and managed allocations by trial</summary>

| Children | Scratch vs Previous | Scratch vs C# | Previous vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | +10.7% / +4.8% / +8.8% | +14.3% / +10.1% / +7.9% | +0.9% / +2.1% / −12.8% |
| 512 sequential | +1.4% / +2.4% / −4.3% | −4.5% / +4.9% / +2.4% | −5.3% / −8.7% / +2.6% |
| 512 random hex | −3.8% / +6.7% / −0.9% | −5.0% / −2.5% / +2.7% | −3.2% / −6.2% / +2.2% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 376 / 388 / 412 | 462 / 463 / 497 | 6,405 / 6,410 / 6,408 |
| 8 sequential | Previous | 379 / 406 / 376 | 471 / 515 / 468 | 9,153 / 9,161 / 9,155 |
| 8 sequential | Scratch | 454 / 382 / 401 | 527 / 477 / 518 | 8,587 / 8,591 / 8,587 |
| 512 sequential | C# | 856 / 947 / 856 | 1,038 / 1,044 / 1,036 | 129,225 / 129,196 / 129,202 |
| 512 sequential | Previous | 860 / 816 / 817 | 996 / 955 / 961 | 102,450 / 102,433 / 102,466 |
| 512 sequential | Scratch | 855 / 898 / 811 | 1,023 / 1,038 / 972 | 102,454 / 102,447 / 102,469 |
| 512 random hex | C# | 889 / 878 / 920 | 1,055 / 1,007 / 998 | 160,669 / 160,671 / 160,592 |
| 512 random hex | Previous | 832 / 840 / 852 | 1,098 / 1,006 / 1,007 | 123,069 / 123,073 / 123,092 |
| 512 random hex | Scratch | 805 / 872 / 864 | 1,060 / 1,037 / 1,045 | 123,067 / 123,060 / 123,148 |

</details>

### Reversed startup order

The first comparison showed a slowdown on small orders. We repeated the same timed schedule with Scratch, Previous, then C# launched in that order. Results remain separate.

| Children | C# (µs) | Previous (µs) | Scratch (µs) | Scratch vs Previous | Scratch vs C# | Previous vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 372.2 | 358.7 | 399.0 | +2.4% (16/36) | +2.7% (15/36) | +1.0% (17/36) |
| 512 sequential | 781.2 | 781.7 | 759.1 | +0.9% (16/36) | −2.9% (21/36) | −4.2% (25/36) |
| 512 random hex | 851.1 | 789.9 | 815.3 | +1.9% (14/36) | −1.4% (21/36) | −2.6% (24/36) |

<details>
<summary>Paired changes, latency, application CPU and managed allocations by trial</summary>

| Children | Scratch vs Previous | Scratch vs C# | Previous vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −1.7% / +5.8% / +6.1% | +1.6% / +6.0% / −1.7% | −0.3% / +6.2% / +0.3% |
| 512 sequential | +1.4% / −2.4% / +1.4% | −4.0% / −2.4% / −1.5% | −5.2% / −4.0% / −3.8% |
| 512 random hex | −0.3% / +5.6% / +1.8% | +0.6% / −6.3% / −0.9% | −0.6% / −8.8% / ≈0.0% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 326 / 404 / 554 | 401 / 470 / 543 | 6,411 / 6,405 / 6,408 |
| 8 sequential | Previous | 323 / 435 / 455 | 407 / 497 / 511 | 9,159 / 9,157 / 9,157 |
| 8 sequential | Scratch | 320 / 428 / 509 | 410 / 510 / 558 | 8,588 / 8,592 / 8,594 |
| 512 sequential | C# | 657 / 902 / 1,053 | 853 / 1,016 / 1,067 | 129,253 / 129,200 / 129,174 |
| 512 sequential | Previous | 626 / 848 / 1,000 | 803 / 1,010 / 1,032 | 102,529 / 102,471 / 102,441 |
| 512 sequential | Scratch | 627 / 872 / 920 | 859 / 1,007 / 1,012 | 102,507 / 102,461 / 102,444 |
| 512 random hex | C# | 664 / 892 / 1,011 | 839 / 1,054 / 1,045 | 160,626 / 160,609 / 160,545 |
| 512 random hex | Previous | 665 / 818 / 1,024 | 887 / 1,032 / 1,129 | 123,126 / 123,081 / 123,052 |
| 512 random hex | Scratch | 653 / 847 / 1,073 | 912 / 1,057 / 1,111 | 123,123 / 123,084 / 123,064 |

</details>

Eight-child allocations averaged 9,156 → 8,588 bytes/request in the original order, and 9,158 → 8,591 in reverse. Conventional C# used about 6,408. Application CPU rose from 485 to 508 µs/request in the first series and from 472 to 493 µs in reverse. Five of six small-order trials were slower. The isolated completion timing does not explain this end-to-end difference. Reversing startup also changes the time of day and background load, so this check cannot identify the cause.

## Eight-child concurrency

**Allocation fell in 72 of 72 paired batches.** Compared with the previous SDK, throughput changed by −0.6% to −2.1%. Trial direction varied at every level. At 64 clients the new reader handled a median 32,665 requests/s, 3.6% behind C# on paired throughput. At 32 clients the gap was 8.7%.

| Clients | Reader | Requests/s | p50 µs | p95 µs | p99 µs | Bytes/request | GC 0/1/2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | C# | 2,035 | 451 | 760 | 1,024 | 6,409 | 3 / 1 / 0 |
| 1 | Previous | 1,867 | 495 | 800 | 1,268 | 9,151 | 5 / 3 / 0 |
| 1 | Scratch | 1,866 | 485 | 805 | 1,284 | 8,585 | 3 / 3 / 0 |
| 8 | C# | 10,947 | 680 | 1,014 | 1,586 | 6,473 | 0 / 0 / 0 |
| 8 | Previous | 10,575 | 715 | 1,044 | 1,615 | 9,457 | 1 / 0 / 0 |
| 8 | Scratch | 9,860 | 710 | 1,166 | 1,740 | 8,964 | 2 / 0 / 0 |
| 32 | C# | 24,810 | 1,123 | 1,821 | 2,430 | 6,595 | 3 / 2 / 0 |
| 32 | Previous | 23,227 | 1,179 | 2,008 | 4,100 | 9,643 | 6 / 3 / 3 |
| 32 | Scratch | 23,265 | 1,190 | 2,395 | 4,211 | 9,149 | 1 / 0 / 0 |
| 64 | C# | 34,039 | 1,679 | 2,791 | 4,064 | 6,644 | 0 / 0 / 0 |
| 64 | Previous | 31,840 | 1,786 | 3,014 | 4,001 | 9,716 | 0 / 0 / 0 |
| 64 | Scratch | 32,665 | 1,742 | 2,686 | 3,589 | 9,218 | 4 / 2 / 2 |

| Clients | Scratch vs | Throughput | p50 | p95 | p99 | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Previous | −0.6% (9/18) | −1.6% (10/18) | +0.5% (8/18) | +0.4% (9/18) | −6.2% (18/18) |
| 1 | C# | −7.7% (7/18) | +5.8% (6/18) | +5.4% (8/18) | +10.0% (6/18) | +33.9% (0/18) |
| 8 | Previous | −2.1% (8/18) | +1.8% (6/18) | +4.8% (6/18) | +13.3% (7/18) | −5.2% (18/18) |
| 8 | C# | −3.5% (4/18) | +4.2% (3/18) | +0.4% (7/18) | −1.9% (9/18) | +38.3% (0/18) |
| 32 | Previous | −0.4% (9/18) | +0.6% (7/18) | +4.3% (8/18) | +10.4% (9/18) | −5.1% (18/18) |
| 32 | C# | −8.7% (7/18) | +6.3% (4/18) | +13.4% (8/18) | +60.8% (6/18) | +38.7% (0/18) |
| 64 | Previous | −0.7% (8/18) | −1.0% (9/18) | −5.2% (11/18) | −5.5% (10/18) | −5.1% (18/18) |
| 64 | C# | −3.6% (7/18) | +2.8% (7/18) | +2.1% (8/18) | −1.1% (10/18) | +38.6% (0/18) |

The 32-client p99 deserves a closer look. Its paired gap to C# was +60.8%, ranging from −4.6% to +72.8% by trial. Pooling the 12,288 individual observations for each reader **within each trial** instead yields p99s of 3.76, 4.55 and 4.08 ms for Scratch, versus 3.82, 3.00 and 3.86 ms for C#. This second calculation weights requests equally and discards round matching. The size of the gap is sensitive to how the tail is summarized.

Garbage collection counts cover just the measured batches. At 32 clients the new reader had one generation 0 collection and no higher-generation collections. Several high-latency batches had no collections. The timing evidence cannot attribute the tail to GC.

<details>
<summary>Throughput and p99 changes by trial</summary>

| Clients | Scratch vs | Throughput by trial | p99 by trial |
| ---: | --- | ---: | ---: |
| 1 | Previous | −0.6% / −4.9% / +6.1% | +0.4% / +30.9% / −26.0% |
| 1 | C# | −9.6% / −2.3% / −14.1% | +18.1% / +12.8% / +7.0% |
| 8 | Previous | +1.4% / −2.4% / −3.5% | +0.2% / +17.2% / +59.8% |
| 8 | C# | +0.4% / −5.4% / −4.8% | −11.7% / +22.5% / +7.8% |
| 32 | Previous | −3.1% / −2.1% / +3.2% | −13.8% / +50.2% / +27.0% |
| 32 | C# | −5.8% / −13.1% / −7.8% | −4.6% / +51.4% / +72.8% |
| 64 | Previous | −4.2% / −1.1% / +6.1% | +16.6% / −5.5% / −16.5% |
| 64 | C# | −5.7% / +5.8% / −9.7% | +38.6% / −34.2% / +14.1% |

</details>

The [load client](Client/Program.cs) ran on the same host as the applications. It used closed-loop HTTP/1.1 workers with one outstanding request each. The three services ran in separate processes with independent PostgreSQL containers. Each pool had 64 slots. After the ordinary service warmup, the client opened the full pool and warmed each service with 8,192 additional requests at 64 clients. The [pool inspector](counters.patch) held every connection at once and verified the lookup had a generic plan on each backend before sampling. It checked the same backend IDs and statement digests afterwards. The custom count stayed fixed and generic plan counts advanced by 49,152 per host per trial.

Three fresh trials each ran six rounds of 2,048 requests per reader and load level. Rotating the readers and reversing their order balanced each relative position. The client alternated ascending and descending concurrency. It checked HTTP 200 and all 621 bytes on **442,368 measured responses**. Throughput includes body checks and time to start and drain each batch. Per-request latency includes receiving and reading the full body and excludes the equality check. The table reports medians of 18 nearest-rank batch percentiles and sums of server GC counter deltas, grouped by generation. The counters can include background work. The client waits for each response, so this test cannot measure queuing under a fixed external arrival rate.

## Environment

Apple M5 Max, 18 logical CPUs, 128 GiB RAM, arm64 macOS 27.2.1. The client and services ran on the host. Docker Engine 29.9.2 had 18 CPUs and 7.75 GiB RAM available to the Linux VM. The machine was shared with other processes and containers. The suites ran sequentially. The same `postgres:17.10-alpine3.24` image was used throughout, with ID `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. Release builds used .NET SDK 10.0.402, runtime 10.0.13 and Npgsql 10.0.3. The launcher used Python 3.13.12 and Node 26.3.1.

## Evidence

| Study | Raw evidence | Summary |
| --- | --- | --- |
| Allocation sites | [C#](serial/traces/conventional.json) · [Previous](serial/traces/inline.json) · [Scratch](serial/traces/scratch.json) | [Bytes and sample counts](serial/traces/summary.json) |
| JSON completion | [Batches](serial/finish.json) | [Process medians](serial/finish-summary.json) |
| Serial HTTP | [SDK pins](serial/sdk.json) · [Readers](serial/readers.json) · [First](serial/first/prepared.json) · [Second](serial/second/prepared.json) · [Third](serial/third/prepared.json) | [Results](serial/summary.json) |
| Reversed startup | [First](reverse/first/prepared.json) · [Second](reverse/second/prepared.json) · [Third](reverse/third/prepared.json) | [Results](reverse/summary.json) |
| Concurrent HTTP | [First](serial/concurrent/first.json.gz) · [Second](serial/concurrent/second.json.gz) · [Third](serial/concurrent/third.json.gz) | [Results](serial/concurrent/summary.json) |

## Reproduce

Replay from the eval root with Python 3.13.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
out="$probe/allocation"
python3.13 -B "$probe/order/test_prepared.py"
python3.13 -B "$probe/hot/compare_hot.py" "$out/serial" --engine native --verify
python3.13 -B "$probe/hot/compare_hot.py" "$out/reverse" --engine native --verify --reverse-start
python3.13 -B "$probe/order/compare_finish.py" "$out/serial" --verify
python3.13 -B "$probe/profile_allocations.py" "$out/serial"
```

For fresh measurements follow [Published SDK inputs](../README.md#published-sdk-inputs) to set `COHESIVE_SDK`. Use the same exports above and run one suite at a time.

```sh
docker pull postgres:17.10-alpine3.24
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --allocation
python3.13 -B "$probe/profile_allocations.py" "$work/serial" --work "$work/load" --study concurrent
(
  cd "$work/serial"
  python3.13 -B "$probe/order/compare_finish.py" results
  python3.13 -B "$probe/hot/compare_hot.py" "$work/reverse" --reverse-start --engine native
)
python3.13 -B "$probe/profile_allocations.py" "$work/serial" --work "$work/profile" --study traces
```
