# Typed PostgreSQL pick-list reader

The endpoint prepares the grouped relation once and calls `pickList.ReadAsync(id, ct)`. The reader binds the location, executes the priority-ordered query and returns `Pick[]`. [Application](PickList.cs) · [SDK release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-08e7bc47) · [Reader change](https://github.com/cohesivesystems/cohesive/pull/609)

The previous pin compiled the application but rejected this grouped `Take(50)` query during startup. The new reader executes the compiler's ordered offset page directly and enforces the row and decoded-byte bounds while reading it. The contract allows 50 rows and gives ASCII order IDs no smaller length limit than PostgreSQL text. The byte budget is therefore `50 × (2³⁰ + 4)`, covering one text value plus an int32 per row. This is a ceiling on cumulative scalar bytes. The reader allocates for the returned data within the same 2 GiB application container limit.

Outside the timed interval, a diagnostic copy of the published HTTP host serves one GET per database state. PostgreSQL's session-local `auto_explain` records the exact command, bound parameters, buffers and observed plan for that GET. The frozen SQL is explained on the same database snapshots. The diagnostic host is removed before warm-up. [Capture code](../reader_plan.py)

## Measured results

All six 600-second trials passed. At each scale all 163 isolated observations matched the historical frozen results. The independent audit verified 115,200 foreground reads, 36,000 commits and the reported p99s. Across all 24 plans, SQL and the typed reader visited 50 candidates initially and 58 under shortage, using `pick_queue` with no blocking queue sort. The captured reader SQL matched [the compiler output](compiled.sql) in all 12 HTTP plans. [Raw evidence and summaries](reader-evidence/summary.json)

| Orders | Run | GET p99 ms | Visibility p99 ms | Final pages ms | DB CPU ms/write | App CPU ms/write | Buffer hits/write |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 1 | 6.70 | 5.43 | 39.86 | 11.36 | 5.80 | 1207.03 |
| 100,000 | 2 | 6.50 | 5.31 | 43.40 | 11.10 | 5.24 | 1206.50 |
| 100,000 | 3 | 6.41 | 5.27 | 35.72 | 10.89 | 5.17 | 1207.16 |
| 1,000,000 | 1 | 6.50 | 5.29 | 41.28 | 11.07 | 5.31 | 1206.51 |
| 1,000,000 | 2 | 6.61 | 5.62 | 83.18 | 11.29 | 5.20 | 1206.04 |
| 1,000,000 | 3 | 6.61 | 5.46 | 38.90 | 11.20 | 5.25 | 1206.53 |

Median work per commit at one million relative to 100,000 orders was 1.01× for database CPU, 1.00× for application CPU and 1.00× for buffer hits.

The [earlier handwritten endpoint and timings](https://github.com/cohesivesystems/cohesive-evals/blob/7670b05/cross-layer/order-fulfillment/pick-list/replay/linq/README.md) and [its raw evidence](evidence/summary.json) are retained. EF and both Cohesive variants were timed in separate sessions.

## Reproduce

Follow the [replay commands](../README.md) using `--linq` for build, `--reader` for qualification and `--require-ranked --audit-p99` for analysis. Use the same isolated page checks and fresh output directories.
