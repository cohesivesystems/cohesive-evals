# Prepared Order Details reads on PostgreSQL 17.10

See the [ordering rerun](../fixed-cost/native/README.md#child-ordering) for the latest PostgreSQL 17.10 comparison. The results below preserve the earlier runs.

The [measured builds](native/sdk.json) used `archive-order` at SDK `dd90c209` plus the recorded edits. [Fresh ordering trials](../README.md#published-sdk-inputs) use later SDK revisions.

**Follow-up.** The [partition collation comparison](../partition/README.md) found a sequential scan on the parent order. Matching the column and query collations reduced eight-child latency by 19.3% in a fresh paired trial series. The ordering results below use the original schema.

**Compact ordering narrowed the latency gap at 512 children. Conventional C# remained faster in all three trials.** With sequential IDs, the gap fell from 14.3% to 9.5%. With random hexadecimal IDs, it fell from 13.8% to 10.6%. The small lead over C# in the [PGlite validation](#validation-on-pglite) did not carry over to native PostgreSQL on Docker Desktop.

At eight children, Cohesive took 32.4% longer than C#. Both Cohesive builds use the original comparison sort below 32 children, so the difference between them in this control cannot be attributed to compact sorting. The small-order gap warrants a separate measurement of fixed request costs.

## Steady-state HTTP latency

`conventional` is the handwritten C# service. `decode` is the previous Cohesive tuple sort and `direct` is [compact ordering](README.md). Times are medians of 36 batch medians. Percentages are medians of the 36 **within-round ratios**, so dividing the displayed times can give a different result. Negative means faster. Counts show how often the first reader in each comparison won.

| Children | C# (µs) | Previous (µs) | Compact (µs) | Previous vs C# | Compact vs previous | Compact vs C# |
|---|---:|---:|---:|---:|---:|---:|
| 8 sequential | 402.8 | 510.4 | 522.6 | +31.2% (2/36) | +2.9% (14/36) | +32.4% (1/36) |
| 512 sequential | 815.7 | 919.1 | 862.9 | +14.3% (3/36) | −4.2% (30/36) | +9.5% (6/36) |
| 512 random hex | 839.6 | 931.1 | 883.5 | +13.8% (9/36) | −2.5% (27/36) | +10.6% (10/36) |

## Variation across trials

Values in each cell follow trial order. Paired changes compare compact ordering with the named reader over 12 rounds per trial.

| Children | vs previous | vs C# |
|---|---:|---:|
| 8 sequential | +1.2% / +10.1% / +2.9% | +29.9% / +27.3% / +39.0% |
| 512 sequential | −6.5% / −1.6% / −4.4% | +4.3% / +11.1% / +11.3% |
| 512 random hex | −6.7% / −2.3% / −1.8% | +4.0% / +10.0% / +12.9% |

HTTP values are medians of batch medians. Application CPU and managed bytes are per-request means from service process counters around each batch. They include background work in that process and exclude the database and client. CPU can exceed elapsed time when threads run in parallel.

| Children | Reader | HTTP (µs) | CPU (µs) | Allocated bytes |
|---|---|---:|---:|---:|
| 8 sequential | C# | 363 / 482 / 284 | 435 / 553 / 384 | 6,410 / 6,404 / 6,401 |
| 8 sequential | Previous | 464 / 601 / 384 | 528 / 604 / 472 | 9,921 / 9,921 / 9,919 |
| 8 sequential | Compact | 479 / 654 / 394 | 524 / 640 / 452 | 9,861 / 9,860 / 9,868 |
| 512 sequential | C# | 781 / 1,094 / 574 | 984 / 1,122 / 852 | 129,227 / 129,211 / 129,313 |
| 512 sequential | Previous | 892 / 1,182 / 660 | 1,032 / 1,217 / 915 | 103,394 / 103,363 / 103,444 |
| 512 sequential | Compact | 822 / 1,180 / 630 | 1,024 / 1,130 / 853 | 103,270 / 103,210 / 103,338 |
| 512 random hex | C# | 814 / 1,043 / 579 | 940 / 1,047 / 813 | 160,740 / 160,649 / 160,692 |
| 512 random hex | Previous | 931 / 1,092 / 668 | 1,112 / 1,193 / 961 | 123,994 / 123,967 / 124,018 |
| 512 random hex | Compact | 870 / 1,121 / 655 | 1,102 / 1,186 / 916 | 123,864 / 123,840 / 123,907 |

At 512 children, compact ordering used less application CPU than the previous reader in every trial. Its managed allocations were about 20% below C# for sequential IDs and 23% below for random IDs. The previous reader already had nearly all of that advantage. Absolute latency varied substantially, with the C# sequential case ranging from 574 to 1,094 µs across trials. The 36 paired rounds share three sets of hosts.

## Measurement and checks

The [launcher](run_native.py) used three fresh sets of .NET 10 Kestrel services. Each service had its own disposable PostgreSQL 17.10 container, a one-connection pool and a persistent HTTP/1.1 client on loopback. Npgsql auto-prepare used 32 slots and a threshold of 12. The [fixture](../indexes/layout.mjs) contained 35,805 shuffled reservations across 4,102 distinct order IDs, with a plain B-tree on `order_id` and fresh statistics.

**Startup and warmup were excluded.** Each service passed the independent fixture checks and warmed for 3,000 requests before sampling. Each trial rotated and reversed the three readers over 12 rounds, with 300 serial GETs per batch for each case and reader. The timer stopped after the full response body arrived. The [client](../../../../../cohesive_evals/order_details/fixture.py) checked every status and body byte against a shared reference validated against independently constructed objects. All 97,200 timed responses matched. This measures a single client on a warm service. It does not establish cold-start cost or concurrent throughput.

The [guard](native/guard/checked.json) checked a transaction at eight rows and 344 bytes, rejected budgets of seven rows or 343 bytes, and exercised the compiled path through 1,025 children without generic fallback. All readers served identical 1,000,000-byte responses for Details and Availability and returned HTTP 422 one byte over. The [boundary hashes](native/boundaries/checked.json) matched the earlier PGlite run.

**Prepared statements.** On all nine sessions, generic plans rose from 2,992 to 13,792 and custom plans stayed at five. That gives 10,800 prepared executions per session. The [snapshots](../hot/prepared.patch) came from the application's pooled connection outside timing. The SQL and parameter types matched between the two Cohesive readers and stayed stable in every trial. Each reader's SQL also matched its earlier PGlite Parse capture. Conventional C# used one text parameter. Cohesive used two text and two boolean parameters. These counters establish aggregate prepared executions. They cannot exclude additional unprepared statements or verify native Bind frames.

**Environment.** Apple M5 Max, 18 CPUs, 128 GiB RAM, arm64 macOS 27.2.1. Docker Desktop 4.97.0, Engine 29.9.2, Linux arm64 VM with 18 CPUs and 7.75 GiB RAM. The inspected `postgres:17.10-alpine3.24` image ID was `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. SDK 10.0.402, .NET runtime 10.0.13, Release, Npgsql 10.0.3, Python 3.13.12 and Node 26.3.1. The database ran inside Docker Desktop while the services and HTTP client ran on macOS.

**Source and evidence.** The [SDK manifest](native/sdk.json) records revision `dd90c20983d7` plus local changes and matches the PGlite validation inputs. That archive used a local ordering patch. Fresh trials export the two published SDK commits described in the [ordering report](README.md#reproduce). The [adapter hashes](native/readers.json) distinguish the two builds. All other application DLLs matched between them. See the [summary](native/summary.json) and raw [first](native/first/prepared.json), [second](native/second/prepared.json) and [third](native/third/prepared.json) trials.

The [earlier failed attempt](native-attempt.json) stopped at Docker image inspection. A separate local bootstrap failed on a System V shared memory request. Both were setup failures and contributed no samples.

## Validation on PGlite

The [validation run](validation/summary.json) used PGlite 0.6.3 (PostgreSQL 19 WebAssembly) and real .NET 10 HTTP hosts. Across all nine sessions, the generic counter rose from 2,997 to 13,797 and the custom counter stayed at five. That accounts for 10,800 timed requests per session and 97,200 in total. Every timed HTTP response matched its status and body reference. Each session's SQL matched the independently captured Parse message.

| Children and ID pattern | Compact ordering vs previous | Compact ordering vs C# | Rounds faster than C# |
|---|---:|---:|---:|
| 8 sequential | −0.1% | +7.1% | 4/36 |
| 512 sequential | −6.5% | −2.1% | 27/36 |
| 512 random hex | −4.1% | −1.4% | 28/36 |

Percentages are medians of within-round HTTP latency ratios. Negative means faster. The improvement over the previous Cohesive reader for 512 children repeated. In the [earlier comparison](README.md), sequential IDs were 4.5% slower than C#. The change in direction between runs makes a general claim of superiority premature.

## Verify the saved results without Docker

The [archive test](test_prepared.py) checks the inspected image ID, workload totals, patch hash, SDK and fixture inputs, SQL, parameter types and boundary responses. It also exercises counter failures with synthetic snapshots.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD"
python3.13 -B "$probe/hot/compare_hot.py" "$probe/order/native" --engine native --verify
python3.13 -B "$probe/hot/compare_hot.py" "$probe/order/validation" --engine pglite --verify
python3.13 -B "$probe/order/test_prepared.py"
```

## Run the native comparison

On a host with Docker access, the local `postgres:17.10-alpine3.24` image, Python 3.13, Node, .NET 10 and the [published SDK history](../README.md#published-sdk-inputs), start in the evaluation repository. Pass the SDK checkout as `COHESIVE_SDK`.

```sh
probe=cross-layer/order-fulfillment/probes/order-details-http
PYTHONPATH="$PWD" python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK"
```

The [launcher](run_native.py) checks the local image, builds all three services, exercises the transaction and size guards, runs three trials in disposable loopback containers, verifies the evidence and prints the summary path. It stops on failure. It never switches engines. Supply `--work` to name a fresh directory outside the checkout. The runner retains raw samples and setup diagnostics.
