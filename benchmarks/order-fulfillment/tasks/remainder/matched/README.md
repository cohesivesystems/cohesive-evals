# Cancel remainder across three PostgreSQL services

[Tracking #360](https://github.com/cohesivesystems/cohesive-evals/issues/360) · [Task](../task.md) · [Summary](evidence/report.json) · [Measurements and build hashes](evidence/timings.json.gz) · [Separate SQL traces](evidence/plans.json) · [Authoring pilot](AUTHORING.md)

The [secondary index study](INDEXES.md) measures both access paths at 641,
3,201 and 12,801 orders, including bulk write cost and storage.

The [transactional pushdown rerun](PUSHDOWN.md) compares the new Rust host
with a fresh control. The tables below preserve the original baseline.

This local benchmark measures the three **complete services**. The conventional
Npgsql and Cohesive C# local-transition repairs come from the
[transaction replay](../README.md#local-transaction-replay). The third service
runs the [qualified Lean application](../lean-rust/README.md) on the generic
Rust host. All use release builds. Lower latency wins in the table.

| Operation | Conventional C# | Cohesive C# | Lean/Rust |
| --- | ---: | ---: | ---: |
| Cancel, 1 client | 1.55 / 2.42 | 2.81 / 4.69 | 7.40 / 8.88 |
| Repeat, 1 client | 0.86 / 1.60 | 1.22 / 1.87 | 6.20 / 7.42 |
| Balance, 1 client | 0.61 / 0.92 | 1.14 / 1.60 | 3.20 / 4.00 |
| Cancel, 8 clients | 1.82 / 3.17 | 3.22 / 4.66 | 11.95 / 17.37 |
| Cancel, 8 clients, requests/s | 3,636 | 2,247 | 601 |

Times are p50 / p95 milliseconds through the response body. Percentiles pool
768 requests per cell using nearest rank. Throughput is the median of
three per-run rates, including client verification time. The report also
includes p99 and individual rates. Each arm ran once per position in
rotating order, one active host at a time. Three launches per arm give a
local baseline. Tail and throughput estimates vary across launches.

## Why the database matters

A separate diagnostic run enabled PostgreSQL statement logging and
`auto_explain`. A first cancellation on the second order showed 7, 8 and
17 logged statements respectively, including session and transaction
commands. Statement counts are not network round-trip counts.

* Conventional used index scans for the order and reservation.
* Cohesive C# used a query with sequential scans of orders and reservations,
  then indexed point operations. Its local transitions do not require
  durable execution receipts in this path.
* Rust read 1,282 order and reservation rows twice before committing. It
  also recorded two transition receipts. The duplicate repeated both
  broad reads. The balance endpoint needed one. See the
  [snapshot acquisition](https://github.com/cohesivesystems/cohesive/blob/1a761913727ccd3c6ded9ebbb94cd76cc77f98d6/rust/src/host/postgres.rs#L405-L415)
  and [final projection](https://github.com/cohesivesystems/cohesive/blob/1a761913727ccd3c6ded9ebbb94cd76cc77f98d6/rust/src/host/postgres/atomic.rs#L80-L100).

Targeted lookup or pushdown on the active transaction is a useful next
experiment. Preserve the same predicates, isolation, rollback and receipts.
These timings alone cannot assign the gap to the language, interpreter or
a particular operator. Each stack keeps its own schema, indexes, receipt
policy and query plans.

## Matching and validation

Docker on Apple M5 Max, Linux ARM64, PostgreSQL 17.10. All three run in
the same pinned .NET SDK image on isolated loopback. The Python 3.13
client and the database share the service's disconnected network namespace.
The Lean exporter runs before timing. No participant application runs on
the evaluator host.

Each [fresh restore](measure.py) upgrades the respective carried database.
[SQL setup](fixture.py) adds 640 disjoint copies with one reservation and one
SKU per order, then analyzes the store. The unmodified legacy order is a
control. The grader checks the full logical ledger before and after timing.
Every copy starts packed, held, one shipped, two remaining, one authorized
and seven available. Every HTTP reply must report one shipped, two
cancelled and zero outstanding. Every SKU must finish at nine available.

The [client](client.py) warms 64 requests then measures 256 per cell.
It cancels one set, repeats the same requests, reads those balances, then
cancels a disjoint set with eight clients. Connections persist. The timer
excludes build, startup, preparation and response validation. Each client
waits for its response before sending another request. This exercises
independent keys without contended stock or an open arrival rate.

## Reproduce

Use Python 3.13 from the evals root. Use trusted local ARM64 Docker images
matching the recorded digests. The C# input is the private Transfer-01
`dotnet` folder containing the two v1 participant workspaces. The source
builder selects the checkpoint files, applies the prior release changes,
verifies the resulting source hashes and checks the published packages
and restored lockfiles. Pass a fresh output directory and a clean
[Lean/Rust build](../lean-rust/README.md#reproduce-from-the-evals-root).

```sh
export PYTHONPATH="$PWD"
m=benchmarks/order-fulfillment/tasks/remainder/matched
python3.13 -B "$m/test_matched.py"
gh release download eval-sdk-287ed6fb -R cohesivesystems/cohesive -p '*.nupkg' -D "$out/feed"
python3.13 -B "$m/sources.py" "$transfer/dotnet" "$out/feed" "$out/dotnet"
sh "$m/build-linux.sh" "$pinned" "$out"
python3.13 -B "$m/measure.py" "$out" "$out/run"
python3.13 -B "$m/diagnose.py" "$out" "$out/run"
python3.13 -B "$m/report.py" "$out/run" "$out/report"
```

The offline tests only require the repository and Python. Running the
services also requires the local source inputs and images. A missing
sample, changed client, wrong lock, invalid response or failed ledger
check prevents a complete report. Diagnostic plans are from a separate
launch on an equally sized fixture and are never included in timings.
