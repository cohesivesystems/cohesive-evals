# Matching the Order Details partition collation

See the [final SDK measurements](../final/README.md#partition-collation) for the latest PostgreSQL 17.10 comparison. The results below preserve the earlier runs.

The [initial comparison](native/sdk.json) used `archive-partition` at SDK `dd90c209` with recorded changes. The [published rerun](pinned/sdk.json) used `archive-pinned` at `dea9eaa7` and `f5239409`. Both eight-child gaps below come from those runs. [Current recipes](../README.md#published-sdk-inputs) use later revisions.

**The eight-child latency gap with conventional C# fell from 30.2% to 2.9% on native PostgreSQL 17.10.** Declaring `"C"` on the partition key let PostgreSQL use the existing primary key for the order lookup. Warm HTTP latency fell 19.3% against the same Cohesive reader with default partition collation. The change won 34 of 36 paired rounds at eight children and improved both 512-child cases in every trial.

In all three [live plan captures](#verification-and-evidence), the default schema scanned the order table, discarded 4,102 rows and hit 31 shared buffer blocks. With matching collation, the scan used both `partition_key` and `order_id` in `cohesive_orders_pkey` and hit three blocks. The conventional service also hit three blocks. All three services used `reservations_by_order` for the children.

## Prepared HTTP results

“Default” and “Aligned” use the same compact reader. Only the partition column collations change. Times are medians of 36 batch medians. Each percentage is the median of the 36 within-round latency ratios expressed as a change. This can differ from dividing the displayed medians. Negative values mean lower latency. Counts show rounds won by the first reader in each comparison.

| Children | C# (µs) | Default (µs) | Aligned (µs) | Default vs C# | Aligned vs default | Aligned vs C# |
|---|---:|---:|---:|---:|---:|---:|
| 8 sequential | 330.5 | 476.7 | 358.8 | +30.2% (3/36) | −19.3% (34/36) | +2.9% (13/36) |
| 512 sequential | 696.0 | 791.4 | 734.5 | +11.0% (8/36) | −8.1% (29/36) | +1.5% (17/36) |
| 512 random hex | 834.2 | 775.6 | 728.0 | +4.8% (13/36) | −6.5% (27/36) | −2.1% (21/36) |

## Variation across trials

Values in each cell follow trial order. Paired changes compare the C collation with the named reader over 12 rounds per trial.

| Children | vs default | vs C# |
|---|---:|---:|
| 8 sequential | −25.6% / −20.0% / −18.6% | +2.1% / +5.1% / +4.0% |
| 512 sequential | −7.2% / −7.5% / −12.1% | +13.4% / −1.0% / +0.1% |
| 512 random hex | −5.7% / −6.9% / −11.5% | −2.4% / +1.8% / −11.4% |

HTTP values are medians of batch medians. Application CPU and managed bytes are per-request means from service process counters around each batch. They include background work in that process and exclude the database and client. CPU can exceed elapsed time when threads run in parallel.

| Children | Reader | HTTP (µs) | CPU (µs) | Allocated bytes |
|---|---|---:|---:|---:|
| 8 sequential | C# | 399 / 336 / 326 | 460 / 438 / 410 | 6,405 / 6,404 / 6,407 |
| 8 sequential | Default | 619 / 423 / 412 | 568 / 490 / 465 | 9,867 / 9,868 / 9,872 |
| 8 sequential | Aligned | 487 / 320 / 359 | 490 / 479 / 448 | 9,866 / 9,865 / 9,868 |
| 512 sequential | C# | 813 / 672 / 689 | 978 / 933 / 866 | 129,225 / 129,215 / 129,319 |
| 512 sequential | Default | 991 / 793 / 766 | 1,018 / 1,021 / 929 | 103,266 / 103,273 / 103,310 |
| 512 sequential | Aligned | 1,023 / 705 / 703 | 1,019 / 934 / 868 | 103,165 / 103,166 / 103,177 |
| 512 random hex | C# | 844 / 943 / 768 | 918 / 953 / 927 | 160,619 / 160,588 / 160,656 |
| 512 random hex | Default | 814 / 767 / 762 | 1,047 / 1,066 / 1,004 | 123,903 / 123,880 / 123,896 |
| 512 random hex | Aligned | 769 / 835 / 724 | 989 / 1,028 / 945 | 123,880 / 123,788 / 123,803 |

The advantage over the default schema repeated despite substantial variation in absolute times. Against C#, the aligned reader remained slightly slower at eight children. At 512, the direction changed between trials for both ID patterns. There is no consistent lead over C#. The collation change made little difference to application allocations.

## Why the original reader scanned orders

The [prior native benchmark](../order/native.md) found the largest relative gap on the eight-child control, which never uses compact sorting. A [one-trial diagnostic](screen/prepared.json) kept compact ordering and switched on [flattened SQL](../flatten/README.md). Reducing the prepared statement from 6,112 to 791 bytes changed paired latency by only −0.2% over 12 rounds. Both versions still scanned the order table.

In a [separate replay](screen/replay.json) on fresh copies of the indexed fixture, PostgreSQL took a median 41 µs for conventional C#, 122 µs for the nested query and 129.5 µs for the flattened query. These are server execution times for the eight-child case. The replay used the captured SQL and parameter types with `plan_cache_mode=force_generic_plan` and `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)`, discarding the first execution and retaining 40 per reader. This diagnostic motivated the schema experiment. Its samples are excluded from the comparison above.

The compiled query compares both key fields under `COLLATE "C"`. The original primary key starts with `partition_key` in the database default collation, followed by `order_id` in `"C"`. [Cohesive #686](https://github.com/cohesivesystems/cohesive/pull/686) makes the leading mapped text partition column use the same collation by default. Explicit schema choices take precedence. The query retains the partition predicate and the plain reservation index.

This fixture has one fixed partition, `local`. The experiment does not assess other collation policies or migration costs. `CreateIfMissing` leaves an existing database unchanged. For an existing database-default partition, explicitly request `"default"` in the mapping to retain it, or migrate the column and its dependent keys and indexes separately.

## Verification and evidence

The original comparison at [1a820607](https://github.com/cohesivesystems/cohesive-evals/tree/1a820607b606661ce6982903316267f75a237adf/cross-layer/order-fulfillment/probes/order-details-http/partition) selected the schema at startup with identical [binaries](native/readers.json) and [SDK sources](native/sdk.json). In this archive alone, `decode` means default collation and `direct` means C collation. The published SDK comparison below uses distinct adapter builds and names each collation.

All 97,200 timed HTTP statuses and bodies matched shared references validated against independent expected objects. Each of nine sessions recorded 10,800 additional generic plans and no additional custom plans. The [guard](native/guard/checked.json) checked transaction reads, row and byte budgets, fallback and 1,025 children. The [boundary responses](native/boundaries/checked.json) matched the earlier run. In a separate fresh database, the optimized service passed the [fulfillment contract](../../../conditions/cohesive/tests/contract_tests.py), including submission, stock compensation and replay. The [52 observations](native/contract.json) include the service and test hashes.

The [summary](native/summary.json) uses the same [host, database image and methodology](../order/native.md#measurement-and-checks) as the previous benchmark, with a fresh set of three trials. Each host warmed for 3,000 requests after startup. Each trial used 12 rotating rounds of 300 serial requests per reader and case, with 35,805 reservations in each database.

| Trial | HTTP samples and counters | Warm plans and collations |
|---|---|---|
| 1 | [Samples](native/first/prepared.json) | [Plans](native/first/plans.json) |
| 2 | [Samples](native/second/prepared.json) | [Plans](native/second/plans.json) |
| 3 | [Samples](native/third/prepared.json) | [Plans](native/third/plans.json) |

## Rerun from published SDK commits

The [pinned run](pinned/sdk.json) compares [compact ordering](https://github.com/cohesivesystems/cohesive/commit/dea9eaa72a61d69509cfd70c5756a4bf8bb1b0a8) with [matching partition collation](https://github.com/cohesivesystems/cohesive/commit/f5239409b514c98ccaea8feaaaf8e0b5ee057075). Only the [PostgreSQL adapter](pinned/readers.json) differs between the two Cohesive hosts. They share the application, SQL and parameter types. Neither service selects its schema with a marker file.

The [summary](pinned/summary.json) covers another 97,200 checked responses. The eight-child gap to C# narrowed from 21.0% to 2.9%. The starting gap varied between runs. Each row below summarizes 36 within-round ratios from this rerun alone.

| Children | C vs default | Rounds faster | C vs conventional C# |
|---|---:|---:|---:|
| 8 sequential | −16.8% | 28/36 | +2.9% |
| 512 sequential | −7.3% | 29/36 | −1.3% |
| 512 random hex | −7.4% | 27/36 | +0.8% |

The [diagnostic](../hot/LookupProbe.cs.in) traces one untimed lookup before the initial counter snapshot. It matches the SQL in the pooled session and keeps the bound values in memory for a single `EXPLAIN ANALYZE EXECUTE` after the last snapshot. It discovers partition collations from primary keys in the catalog. All three runs again showed a sequential order scan for `default_collation` and an index scan using both key columns for `c_collation`.

| Trial | HTTP samples and counters | Plans and partition columns |
|---|---|---|
| 1 | [Samples](pinned/first/prepared.json) | [Plans](pinned/first/plans.json) |
| 2 | [Samples](pinned/second/prepared.json) | [Plans](pinned/second/plans.json) |
| 3 | [Samples](pinned/third/prepared.json) | [Plans](pinned/third/plans.json) |

## Reproduce

From the evaluation repository, check the saved measurements and plan evidence without Docker.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD"
python3.13 -B "$probe/hot/compare_hot.py" "$probe/partition/native" --engine native --verify
python3.13 -B "$probe/hot/compare_hot.py" "$probe/partition/pinned" --engine native --verify
python3.13 -B "$probe/order/test_prepared.py"
```

Fresh trials use two later revisions that share the strict compiled projection API. The archived measurements above retain their original SDK pins. Use a [local copy of the published SDK history](../README.md#published-sdk-inputs), Docker with `postgres:17.10-alpine3.24`, Node and .NET 10. The launcher uses disposable copies of the baseline services and writes to a fresh directory.

```sh
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --partition
```
