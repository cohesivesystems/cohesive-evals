# Secondary index scaling for cancel remainder

[Tracking #367](https://github.com/cohesivesystems/cohesive-evals/issues/367) · [SDK #1059](https://github.com/cohesivesystems/cohesive/pull/1059) · [Deployment](Indexed.lean) · [Report](evidence/indexes/report.json) · [Raw trials](evidence/indexes/trials.json.gz)

The reservation index made the largest difference at **12,801 orders**.
First cancellation p50 fell from 5.28 to 1.58 ms and eight-client throughput
rose from 1,005 to 2,410 requests/s. At 641 orders the first-cancel medians
differed by only 0.024 ms, and p95 was higher with the index.

One [Rust release binary](https://github.com/cohesivesystems/cohesive/tree/c370ac8086cbda3fd013252869e261f4fbc1dcc9/rust)
runs the same Lean application in both conditions. The [control](README.md)
already pushes predicates into PostgreSQL. The only deployment difference
is the following storage binding.

```lean
placements := [
  store Reservation (.postgres Benchmark.database)
    (indexes := [path% orderId])
]
```

## HTTP observations

Times in milliseconds. First cancellation uses one client. The last column
uses eight clients cancelling different orders.

| Orders | Access | Cancel p50 / p95 | Repeat p50 | Balance p50 | Cancel requests/s |
| ---: | --- | ---: | ---: | ---: | ---: |
| 641 | Scan | 1.526 / 2.885 | 0.893 | 0.604 | 2,324 |
| 641 | Indexed | 1.502 / 3.091 | 0.652 | 0.441 | 2,498 |
| 3,201 | Scan | 2.283 / 3.486 | 1.585 | 1.000 | 1,880 |
| 3,201 | Indexed | 1.074 / 2.591 | 0.560 | 0.417 | 2,336 |
| 12,801 | Scan | 5.280 / 7.623 | 4.080 | 2.269 | 1,005 |
| 12,801 | Indexed | 1.584 / 2.878 | 0.775 | 0.541 | 2,410 |

Each condition includes six independent launches. Percentiles pool
1,536 timings per cell and throughput is the median of six rates. All
36,864 timed requests and all initial and final ledger checks passed.
The 12,801-order control includes a 196 requests/s outlier. Its other five
rates were 847–1,093, below all six indexed rates of 2,173–2,775.
Small differences are sensitive to machine load.

## Cost of maintaining the index

| Orders | Insert ms, scan / indexed | WAL bytes, scan / indexed | Secondary index |
| ---: | ---: | ---: | ---: |
| 641 | 5.248 / 5.402 | 835,077 / 884,842 | 48 KiB |
| 3,201 | 25.356 / 28.221 | 4,254,727 / 4,528,991 | 160 KiB |
| 12,801 | 113.388 / 128.135 | 17,199,234 / 18,336,738 | 616 KiB |

Medians over the same six restores per condition. Offline setup installs
and qualifies the index on the original checkpoint before loading more
data. PostgreSQL `EXPLAIN (ANALYZE, WAL, TIMING OFF)` then measures the
single bulk INSERT of one order, SKU and reservation per additional order.
The largest insert took 13% longer and logged 6.6% more bytes.
This measures fixture insertion, excluding index creation, commit latency
and API work. Size is the main fork of secondary indexes immediately after
loading. The control has no secondary index.

## Method and limits

* [Runner](index_scale.py) on Apple M5 Max, Docker Desktop Linux ARM64,
  PostgreSQL 17.10. Use the [matched client](client.py), original
  partial-release database, upgrade and isolated loopback topology.
  Three rotations of the sizes, then three with the order of the two
  deployments reversed within each pair. Only one service runs at a time.
* Each size includes the carried order and 640, 3,200 or 12,800 copies.
  Keep the same 640 active keys across sizes, including warmups. Audit
  every order before and after, including untouched background keys.
  Results cover a warm working set with one reservation per order.
* After each timed run, restart the service with statement diagnostics
  and force generic PostgreSQL plans for a separate balance probe. All
  18 controls scanned the shared entity table and filtered respectively
  1,922, 9,602 and 38,402 rows. All 18 indexed probes used a bitmap heap
  scan returning one reservation. The reverse pass additionally captured
  the child bitmap index name, matching the qualified index in all nine
  probes. The order lookup retained its primary key. These probes show
  generic plan eligibility. The timed runs use default plan selection.
* The [evidence replay](index_report.py) checks the condition sequence,
  archive, deployment baseline, access paths, costs and sample counts.
  This isolates the index on Lean/Rust. See the [three-service comparison](PUSHDOWN.md)
  for the separate C# measurements.

## Reproduction

From the evals root run the offline checks with Python 3.13.

```sh
export PYTHONPATH="$PWD"
m=benchmarks/order-fulfillment/tasks/remainder/matched
python3.13 -B "$m/test_index_scale.py"
```

For a live run use a clean absolute output directory, a local Cohesive
repository containing `c370ac8086cbda3fd013252869e261f4fbc1dcc9`, its Lean toolchain,
Z3, Cargo and the matched ARM64 Docker images. The builder exports both
deployments from source. The control must match the previous artifact
byte for byte and the indexed deployment may only add the named lookup.

```sh
set -e
sh "$m/build-index.sh" "$sdk" "$out"
python3.13 -B "$m/index_scale.py" "$out" "$out/run"
python3.13 -B "$m/index_scale.py" --reverse "$out" "$out/reverse"
python3.13 -B "$m/index_report.py" "$out" "$out/report"
```
