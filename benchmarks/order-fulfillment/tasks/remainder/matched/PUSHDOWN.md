# PostgreSQL catalog pushdown for cancel remainder

[Tracking #364](https://github.com/cohesivesystems/cohesive-evals/issues/364) · [Runtime #1055](https://github.com/cohesivesystems/cohesive/pull/1055) · [Original benchmark](README.md)

First cancellation latency for Lean/Rust fell **74%** at p50. Eight-client
throughput rose **3.49×**. Both figures compare the new host with a fresh
run of the original binary. The original [Lean deployment](../lean-rust/README.md),
PostgreSQL schema, data, client and .NET binaries are unchanged.

## Matched services with the new host

| Operation | Conventional C# | Cohesive C# | Lean/Rust |
| --- | ---: | ---: | ---: |
| First cancel | 1.449 / 2.006 | 2.860 / 4.652 | 1.884 / 2.767 |
| Duplicate | 0.877 / 1.485 | 1.281 / 1.676 | 1.069 / 1.541 |
| Balance | 0.434 / 0.643 | 1.204 / 1.632 | 0.815 / 1.160 |
| Cancel, 8 clients | 1.590 / 2.372 | 3.312 / 5.092 | 3.348 / 4.193 |
| Cancel, 8 clients, requests/s | 4,478 | 2,175 | 2,345 |

Latency cells are p50 / p95 milliseconds, one client unless indicated.
The [original method](README.md#matching-and-validation) pools 768 requests
per cell across three rotations and takes the median of the three throughput
samples. In each matrix 9,216 timed replies and all before/after ledgers
passed on nine independent database restores. The load uses disjoint keys.

## Fresh control with the previous host

| Operation | Conventional C# | Cohesive C# | Lean/Rust |
| --- | ---: | ---: | ---: |
| First cancel | 1.308 / 2.227 | 3.577 / 5.178 | 7.122 / 8.307 |
| Duplicate | 0.958 / 2.571 | 1.401 / 1.824 | 6.113 / 6.928 |
| Balance | 0.574 / 0.892 | 1.129 / 1.665 | 3.343 / 3.921 |
| Cancel, 8 clients | 1.653 / 2.593 | 3.186 / 5.682 | 11.606 / 16.863 |
| Cancel, 8 clients, requests/s | 4,275 | 1,927 | 672 |

The optimized matrix ran first. We then repeated all three services
with the archived executable to check variation against [#363](README.md).
These are two blocks of local measurements on Docker Desktop, Linux ARM64
on Apple M5 Max. Host conditions can shift between blocks. Rust throughput
ranges were 588–683 and 2,217–2,364 requests/s. The new Rust range overlaps
Cohesive C# at 1,813–2,227, so their throughput ranking needs more runs.
The conventional service remains faster here.

## What PostgreSQL did

A separate instrumented launch for each service collected plan scans for
a first cancellation, duplicate and balance read. Rust used the same
statement sequence in both runs, including both receipt inserts on a first
cancellation. It made two catalog reads for each POST and one for the GET.

* Each prior read returned 1,282 entity rows to the host.
* Each new read returned one order by index and one reservation by a
  filtered sequential scan. That scan discarded 1,922 rows. PostgreSQL
  still has to examine the shared table for the reservation.
* The [adapter](https://github.com/cohesivesystems/cohesive/blob/d5dda7f3f126bbd0767e88ed1bd54155cb2b184b/rust/src/host/postgres/catalog.rs)
  binds both filters in one statement on the active transaction. Rust still
  checks the acquired rows and evaluates all logical operators. Only acquired
  candidates count against the 20,000-row snapshot budget.

The next scaling experiment is an index for declared JSONB lookup fields
across increasing table sizes. Measure write and storage costs alongside
read latency. No such index was added in this run.

## Evidence and reproduction

| Run | Statistics | Raw samples and build hashes | Separate plans |
| --- | --- | --- | --- |
| New | [Report](evidence/pushdown/report.json) | [Samples](evidence/pushdown/timings.json.gz) | [Plans](evidence/pushdown/plans.json) |
| Control | [Report](evidence/control/report.json) | [Samples](evidence/control/timings.json.gz) | [Plans](evidence/control/plans.json) |

From the evals root, replay both reports offline with Python 3.13.

```sh
export PYTHONPATH="$PWD"
m=benchmarks/order-fulfillment/tasks/remainder/matched
python3.13 -B "$m/test_pushdown.py"
```

For a live rerun, first prepare the original [matched inputs](README.md#reproduce).
Set `original` to that output directory containing `lean-rust` and `dotnet`,
`sdk` to a Cohesive checkout containing the commit below and `out` to
a fresh absolute path. The original host was built from `1a761913`.
Only the runtime is rebuilt. The packaged application stays byte-identical.

```sh
set -e
mkdir -p "$out/pinned"
git -C "$sdk" archive -o "$out/pinned/sdk.tar" d5dda7f3f126bbd0767e88ed1bd54155cb2b184b rust
cp "$original/lean-rust/Candidate.cohesive" "$out/pinned/"
cp -R "$original/dotnet" "$out/dotnet"
sh "$m/build-linux.sh" "$out/pinned" "$out"
for run in pushdown control; do
  inputs="$out"
  if [ "$run" = control ]; then inputs="$original"; fi
  python3.13 -B "$m/measure.py" "$inputs" "$out/$run"
  python3.13 -B "$m/diagnose.py" "$inputs" "$out/$run"
  python3.13 -B "$m/report.py" "$out/$run" "$out/$run-report"
done
```
