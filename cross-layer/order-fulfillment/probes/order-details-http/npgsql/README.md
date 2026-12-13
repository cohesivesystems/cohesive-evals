# Native Order Details and Npgsql execution

The [allocation and concurrency study](../allocation/README.md) uses this pooled reader as its baseline.

**Holding a connection for sequential reads cut eight-child HTTP latency by 2.6% against the same SDK with per-call pooling.** Cohesive was 1.7% slower than C# when both held a connection. In a separate comparison with ordinary pooling on all readers, shorter SQL cut latency by 2.3% against the previous SDK and left a 3.4% gap to C#. These are paired results from separate experiments. The two gains cannot be added.

The new [SDK](https://github.com/cohesivesystems/cohesive/commit/9f17eda8b7f7ad34f2f4038aab6024194f8af226) offers `OpenKeyedWebJsonSessionAsync` for a bounded sequence of reads. Dispose the session promptly. It occupies one pool slot and retains server session state across calls. Each read still executes a fresh command with its own statement snapshot. Use it within one trust boundary and keep ordinary per-call pooling for independent concurrent requests.

## Reading the results

Each latency is the median of 36 batch medians in microseconds. Percentages are the median of the 36 **within-round ratios** minus one. Negative means faster. Counts show how often the first named reader was faster. Independent medians can reverse the paired ordering, as they did for the eight-child pooled comparison. Each expansion gives the three trials in collection order.

## Npgsql execution profile

**The largest repeatable saving came from keeping the connection open across a batch.** On the exact same prepared statement with fresh commands, that cut 30.54 µs (12.3%) per eight-child read. It won all 36 paired rounds. The three trial medians were 35.21, 25.10 and 27.73 µs saved. Reusing only the command saved 4.99 µs. Both applications normally return connections to the pool, so the larger saving is available to both. It does not explain the entire difference between the readers.

The [driver](Driver/Program.cs) used the service's Npgsql 10.0.3 binary without HTTP or JSON. It checked each returned row against the warmed reference by child ID. Each of two series used three fresh trials, six variants, 600 warmups per variant and 12 rotated and reversed rounds of 300 reads each. The [verifier](../profile_execution.py) checks the schedule, SQL, row counts and prepared executions on one PostgreSQL backend per trial. The [raw timings](driver-data) cover 129,600 measured calls.

The first series compared the original 6,056-character query with constants substituted for its two boolean parameters, a handwritten 329-character equivalent for this fixture, and the same short SQL padded with spaces to the original length. Explicitly opening and closing a connection on every call changed little. Keeping both connection and command saved 44.05 µs. The second series separated those changes by crossing connection lifetime with command reuse. Retained commands had their values cleared and rebound for each call.

| Change vs fresh command and per-call checkout, unless specified | Total Δ µs | Synchronous dispatch Δ µs | Await Δ µs | Faster rounds |
| --- | ---: | ---: | ---: | ---: |
| Boolean constants only (first series) | −1.40 | −0.20 | −1.24 | 19/36 |
| Short SQL vs padded (second series) | −5.96 | −1.28 | −4.60 | 30/36 |
| Short SQL (second series) | −8.69 | −1.60 | −7.08 | 29/36 |
| Reuse command only | −4.99 | −1.85 | −2.15 | 27/36 |
| Hold connection only | −30.54 | −0.67 | −29.51 | 36/36 |
| Reuse command vs fresh on held connection | −2.41 | −1.81 | −0.18 | 24/36 |

Each delta is a separate median of matched differences. Total spans setup through disposal, excluding acquisition and release outside a retained batch. The [summary](driver-data/summary.json) also breaks out construction, reading and disposal. Timestamps around `ExecuteReaderAsync` split work before the task returns from waiting for the reader. That interval fell by 30.04 µs, almost entirely during the await. The measurements include server work, transport and continuation scheduling. They cannot isolate the cost of a server reset or attribute the whole interval to driver CPU. [Npgsql's data source command](https://github.com/npgsql/npgsql/blob/d3768398c17877b3a916c3c4d87e8e11698991fc/src/Npgsql/NpgsqlDataSourceCommand.cs) normally opens a connection and arranges to close it with the reader. The SDK preserves that lifecycle for ordinary requests.

### Replication

A fresh run of the consolidated profiler confirmed the ranking. Holding the connection saved 40.72 µs (10.0%, 29/36 rounds) and command reuse alone saved 6.20 µs (20/36). The three connection savings were 50.29, 47.21 and 35.14 µs. The [repeat summary](driver-repeat/summary.json) covers another 129,600 calls. The original profile used the two series separately before the SDK change. The repeat used the combined runner with the previous reader from the fresh pooled comparison. Both used the same provider binary and SQL. We kept the series separate because the machine was busier during the repeat.

## Pooled requests

[Previous](https://github.com/cohesivesystems/cohesive/commit/187b3539c7d980f98638ef293b20ba094bde4671) and [Inline](https://github.com/cohesivesystems/cohesive/commit/9f17eda8b7f7ad34f2f4038aab6024194f8af226) use the same two-argument `PrepareKeyedWebJson(false, true)` call. The new version requests direct joins when the schema proves presence through non-null fields. The [captured SQL](execution/first/prepared.json) shrank from 6,056 characters and four parameters to 735 and two. The SDK keeps the left joins and removes two redundant boolean inputs. The 329-character diagnostic query above is only a control. Callers can still set `flattenJoins: false`.

At eight children the paired change was −2.3%, with one of three trials slower. Managed allocation fell from about 9,570 to 9,155 bytes/request, versus 6,405 for C#. The [previous run](../parameters/README.md) measured a 4.4% gap to C# on the old SDK. Here that same revision was 6.2% slower than C#. Use the within-run comparison to assess the change.

| Children | C# (µs) | Previous (µs) | Inline (µs) | Inline vs Previous | Inline vs C# | Previous vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 340.4 | 341.4 | 347.8 | −2.3% (21/36) | +3.4% (12/36) | +6.2% (12/36) |
| 512 sequential | 717.0 | 703.2 | 708.9 | −2.5% (22/36) | −3.5% (23/36) | ≈0.0% (18/36) |
| 512 random hex | 784.7 | 765.7 | 761.1 | +0.1% (18/36) | +1.2% (17/36) | +1.8% (17/36) |

<details>
<summary>Paired changes, latency, application CPU and managed allocations by trial</summary>

| Children | Inline vs Previous | Inline vs C# | Previous vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | +0.9% / −3.0% / −2.3% | +5.4% / +2.2% / +4.1% | −0.3% / +6.5% / +7.2% |
| 512 sequential | −5.1% / −3.3% / −1.5% | −5.3% / −2.7% / −3.0% | +5.7% / −1.9% / −0.6% |
| 512 random hex | −4.6% / −0.1% / +1.0% | +0.3% / +3.1% / −1.5% | −0.2% / +2.7% / +1.8% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 354 / 475 / 311 | 469 / 474 / 404 | 6,404 / 6,406 / 6,405 |
| 8 sequential | Previous | 365 / 454 / 328 | 473 / 504 / 441 | 9,569 / 9,568 / 9,572 |
| 8 sequential | Inline | 358 / 425 / 321 | 464 / 468 / 414 | 9,156 / 9,154 / 9,154 |
| 512 sequential | C# | 698 / 909 / 675 | 915 / 978 / 915 | 129,271 / 129,285 / 129,244 |
| 512 sequential | Previous | 712 / 880 / 643 | 876 / 905 / 858 | 102,915 / 102,891 / 102,925 |
| 512 sequential | Inline | 687 / 826 / 693 | 876 / 912 / 913 | 102,498 / 102,474 / 102,496 |
| 512 random hex | C# | 797 / 855 / 716 | 911 / 910 / 900 | 160,619 / 160,591 / 160,639 |
| 512 random hex | Previous | 728 / 855 / 770 | 962 / 1,006 / 944 | 123,541 / 123,515 / 123,524 |
| 512 random hex | Inline | 741 / 990 / 736 | 1,009 / 1,006 / 972 | 123,128 / 123,060 / 123,120 |

</details>

## Connection lifetime

The [C# control](conventional.patch) and [SDK session](direct.patch) each acquired a single connection before the timed requests and returned it after the last batch. Both reported exactly 10,800 leased calls per trial. Warmup used separate leases. The SDK pooled reader used the same adapter DLL, statement and parameter types as the SDK session. The last column compares **different connection policies**. Use the preceding column to compare the two leased readers.

Absolute times were higher in this series. The shared machine's one-minute load average exceeded 20 during the run. Compare readers within a round and avoid subtracting timings across studies.

Eight-child latency fell in all three trials (−3.8%, −10.4%, −0.6%). The session saved about 358 allocated bytes per request and reduced mean application CPU from 629 to 543 µs. At 512 children, holding the connection lowered paired latency by 4.1% for sequential IDs and 2.0% for random IDs. Both larger cases had at least one slower trial.

| Children | C# leased (µs) | Pooled (µs) | Leased (µs) | Leased vs Pooled | Leased vs C# | Pooled vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 729.3 | 815.6 | 762.3 | −2.6% (22/36) | +1.7% (14/36) | +13.1% (10/36) |
| 512 sequential | 1215.4 | 1283.1 | 1223.7 | −4.1% (22/36) | −0.7% (19/36) | +4.8% (11/36) |
| 512 random hex | 1194.1 | 1317.1 | 1276.7 | −2.0% (21/36) | +3.2% (14/36) | +6.9% (10/36) |

<details>
<summary>Paired changes, latency, application CPU and managed allocations by trial</summary>

| Children | Leased vs Pooled | Leased vs C# | Pooled vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | −3.8% / −10.4% / −0.6% | +1.6% / +5.0% / +1.0% | +7.7% / +15.8% / +10.8% |
| 512 sequential | −2.0% / +0.5% / −10.8% | +6.0% / −3.6% / −4.1% | +5.7% / +1.5% / +7.3% |
| 512 random hex | −3.6% / +1.8% / −4.5% | −2.9% / +9.6% / +2.0% | +7.4% / +6.5% / +6.5% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# leased | 815 / 740 / 588 | 527 / 511 / 495 | 5,901 / 5,903 / 5,903 |
| 8 sequential | Pooled | 878 / 847 / 567 | 653 / 648 / 586 | 9,156 / 9,155 / 9,148 |
| 8 sequential | Leased | 823 / 749 / 632 | 566 / 540 / 523 | 8,796 / 8,793 / 8,798 |
| 512 sequential | C# leased | 1,312 / 1,346 / 987 | 1,010 / 1,018 / 984 | 128,715 / 128,651 / 128,666 |
| 512 sequential | Pooled | 1,353 / 1,367 / 1,072 | 1,165 / 1,167 / 1,103 | 102,391 / 102,400 / 102,434 |
| 512 sequential | Leased | 1,337 / 1,326 / 963 | 1,006 / 1,050 / 944 | 102,010 / 102,028 / 102,037 |
| 512 random hex | C# leased | 1,268 / 1,281 / 1,131 | 956 / 1,045 / 989 | 160,090 / 160,076 / 160,145 |
| 512 random hex | Pooled | 1,340 / 1,420 / 1,209 | 1,164 / 1,189 / 1,229 | 123,031 / 123,022 / 123,070 |
| 512 random hex | Leased | 1,256 / 1,398 / 1,127 | 1,050 / 1,077 / 1,079 | 122,672 / 122,663 / 122,673 |

</details>

## Child ordering

The [ordering study](order/sdk.json) compares [tuple sorting](https://github.com/cohesivesystems/cohesive/commit/ac68738e382bec15c1dbdc54b8ed12b1c35f4b43) (`ac68738e`) and [compact sorting](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026) (`631a137a`). Both still force C on the lookup.

Compact ordering remained slower than C# in all three cases. Compared with tuple sorting it helped most for 512 sequential IDs (−3.5%, 31/36). The eight-child case regressed 3.0%. This comparison uses the earlier SDK versions to answer the original ordering question separately.

| Children | C# (µs) | Tuple (µs) | Compact (µs) | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 sequential | 319.1 | 409.5 | 424.8 | +3.0% (13/36) | +36.8% (3/36) | +34.2% (0/36) |
| 512 sequential | 651.7 | 720.5 | 704.2 | −3.5% (31/36) | +8.9% (6/36) | +14.4% (4/36) |
| 512 random hex | 669.8 | 760.0 | 742.6 | −1.0% (22/36) | +12.7% (2/36) | +14.3% (4/36) |

<details>
<summary>Paired changes, latency, application CPU and managed allocations by trial</summary>

| Children | Compact vs Tuple | Compact vs C# | Tuple vs C# |
| --- | ---: | ---: | ---: |
| 8 sequential | +2.2% / +3.7% / +4.4% | +38.8% / +21.3% / +34.2% | +37.2% / +27.9% / +30.1% |
| 512 sequential | −4.0% / −3.4% / −3.0% | +9.5% / +10.0% / +5.6% | +15.4% / +14.1% / +11.8% |
| 512 random hex | −2.2% / −0.4% / +3.5% | +12.2% / +12.2% / +14.4% | +14.9% / +13.8% / +17.4% |

| Children | Reader | HTTP µs by trial | CPU µs/request | Bytes/request |
| --- | --- | ---: | ---: | ---: |
| 8 sequential | C# | 286 / 386 / 332 | 355 / 444 / 400 | 6,398 / 6,405 / 6,412 |
| 8 sequential | Tuple | 397 / 538 / 426 | 400 / 516 / 465 | 9,912 / 9,914 / 9,918 |
| 8 sequential | Compact | 395 / 443 / 432 | 396 / 473 / 468 | 9,863 / 9,859 / 9,857 |
| 512 sequential | C# | 600 / 736 / 705 | 753 / 852 / 862 | 129,269 / 129,239 / 129,260 |
| 512 sequential | Tuple | 706 / 801 / 762 | 850 / 970 / 999 | 103,464 / 103,422 / 103,400 |
| 512 sequential | Compact | 672 / 830 / 744 | 806 / 952 / 953 | 103,346 / 103,306 / 103,293 |
| 512 random hex | C# | 633 / 847 / 697 | 769 / 935 / 902 | 160,659 / 160,651 / 160,673 |
| 512 random hex | Tuple | 728 / 826 / 802 | 910 / 1,040 / 1,031 | 124,030 / 124,005 / 123,996 |
| 512 random hex | Compact | 704 / 884 / 812 | 900 / 1,038 / 1,155 | 123,930 / 123,900 / 123,870 |

</details>

## Measurement and verification

The [launcher](../order/run_native.py) exported the [pinned revisions](../../../../../cohesive_evals/order_details/experiments.py) with `git archive`. Each comparison ran three trials with fresh Kestrel services and PostgreSQL instances. Each host used a single-connection pool and 32 auto-prepare slots with a 12-use threshold. The fixture contained 35,805 shuffled reservations for 4,102 orders with a plain B-tree on reservation order ID.

One client sent serial requests over persistent HTTP/1.1 connections. Fixture checks, startup and 3,000 warmups per host preceded sampling. Each trial rotated and reversed the readers across 12 rounds, alternating case order. Each reader served one 300-request batch per case per round. The [client](../../../../../cohesive_evals/order_details/fixture.py) timed through receipt of the full response and then verified status and body bytes. The CPU and allocation figures are application process deltas per batch divided by the number of requests. These results do not measure concurrent throughput, pool contention or cold starts.

Across 27 hosts, each generic plan counter advanced from 2,994 to 13,794 and each custom count stayed at five. That accounts for 10,800 prepared executions per host, 97,200 per comparison and **291,600 checked HTTP responses**. The [verifier](../../../../../cohesive_evals/order_details/prepared.py) checks SQL, source tables, parameter types, build identity and prepared counters. The [tests](../order/test_prepared.py) also check statement shape and plans. Both current SDK queries used `cohesive_orders_pkey` with `partition_key = $2 AND order_id = $1` on the default column collation. See the [pooled plans](execution/first/plans.json) and [session plans](session/first/plans.json).

The separate [strict guard](execution/guard/checked.json) checked reads through 1,025 children. The transaction passed at eight rows and 344 bytes and rejected limits of seven rows and 343 bytes. [Details and Availability](execution/boundaries/checked.json) succeeded at 1,000,000 bytes and returned HTTP 422 one byte over. These untimed checks exercise the ordinary reader. The SDK tests cover session ownership, cancellation, strict failures and visibility of committed changes.

### Environment

Apple M5 Max, 18 logical CPUs, 128 GiB RAM, arm64 macOS 27.2.1. The client and services ran on the host. Docker Engine 29.9.2 had 18 CPUs and 7.75 GiB RAM available to the Linux VM. The machine was shared with other processes and containers. The three suites ran sequentially. The same `postgres:17.10-alpine3.24` image was used throughout, with ID `sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193`. Release builds used .NET SDK 10.0.402, runtime 10.0.13 and Npgsql 10.0.3. The launcher used Python 3.13.12 and Node 26.3.1.

## Evidence

The [repeat driver measurements](driver-repeat) use the same format as the original profile and are summarized separately.

Each HTTP directory contains the SDK revisions, reader identities, guard and boundary checks, raw trial samples and summary. The execution and session directories also contain query plans.

| Study | Inputs | Measurements | Summary |
| --- | --- | --- | --- |
| Npgsql controls | [Driver](Driver/Program.cs) | [Query shape](driver-data/shape) and [connection lifetime](driver-data/lifetime) | [Paired intervals](driver-data/summary.json) |
| Pooled requests | [SDK](execution/sdk.json) · [Readers](execution/readers.json) | [Trial 1](execution/first/prepared.json) · [Trial 2](execution/second/prepared.json) · [Trial 3](execution/third/prepared.json) | [Results](execution/summary.json) |
| Connection lifetime | [SDK](session/sdk.json) · [Readers](session/readers.json) | [Trial 1](session/first/prepared.json) · [Trial 2](session/second/prepared.json) · [Trial 3](session/third/prepared.json) | [Results](session/summary.json) |
| Child ordering | [SDK](order/sdk.json) · [Readers](order/readers.json) | [Trial 1](order/first/prepared.json) · [Trial 2](order/second/prepared.json) · [Trial 3](order/third/prepared.json) | [Results](order/summary.json) |

## Reproduce

Replay from the evaluation repository root with Python 3.13. No database is required.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/npgsql"
python3.13 -B "$probe/order/test_prepared.py"
python3.13 -B "$probe/profile_execution.py" "$root/driver-data"
python3.13 -B "$probe/profile_execution.py" "$root/driver-repeat"
for study in execution session order; do
  python3.13 -B "$probe/hot/compare_hot.py" "$root/$study" --engine native --verify
done
```

For fresh trials, follow [Published SDK inputs](../README.md#published-sdk-inputs) to set `COHESIVE_SDK`. Use the environment above and run each suite in sequence. The driver uses the previous reader's binary, query and fixture from the new execution workspace.

```sh
set -e
docker pull postgres:17.10-alpine3.24
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/execution" --execution
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/order"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/session" --session
python3.13 -B "$probe/profile_execution.py" "$work/drivers" --prepared "$work/execution"
```
