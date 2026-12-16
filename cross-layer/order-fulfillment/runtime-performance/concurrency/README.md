# Inventory concurrency on PostgreSQL

**For a frequently contested SKU, use `.serialized` on this build.**
Six callers on one SKU completed about twice as many reservations per second
with serialization. Median trial p95 fell from 68.6 to 17.9 ms. Optimistic
execution needed 7,320 extra attempts for 2,880 completions in that scenario.
All 12 matched comparisons favored serialization on the hot SKU, as did all
12 with two callers per SKU.

This measures the G0 inventory command from
[cohesive#950](https://github.com/cohesivesystems/cohesive/pull/950)
at [01ded3a0](https://github.com/cohesivesystems/cohesive/tree/01ded3a067ff43d2459bedd7f8170696aa344db9).
The HTTP host drains its workflow queue with one consumer. We expose the
existing [takeStock](https://github.com/cohesivesystems/cohesive/blob/01ded3a067ff43d2459bedd7f8170696aa344db9/lean/Examples/Shared/StockEvents.lean)
as a named command in [Reserve.lean](Reserve.lean) to put concurrent requests
through the real adapter. The timing excludes HTTP, the rest of the workflow,
browser previews and agent authoring. The benchmark makes no change to scoring.

## Results

Both runs used the same [manifest](evidence/manifest.json). Each row covers
12 pairs. Rates are logical completions per second. Latencies include every
retry. Columns show optimistic then serialized. The ratio is the median of
the 12 within-pair rate ratios. The other columns are medians of individual
trial statistics, so dividing the displayed rates can give a different number.

| Callers / active SKUs | Completions/s | p50 ms | p95 ms | p99 ms | Paired rate ratio | Serialized wins |
|---|---:|---:|---:|---:|---:|---:|
| 1 / 1 | 250 → 279 | 3.7 → 3.4 | 5.6 → 5.3 | 8.5 → 9.1 | 1.10× | 8/12 |
| 6 / 6 | 871 → 1,115 | 6.0 → 4.8 | 10.2 → 7.4 | 18.5 → 12.2 | 1.47× | 9/12 |
| 6 / 3 | 540 → 1,042 | 6.2 → 5.3 | 31.1 → 7.6 | 63.6 → 15.5 | 1.92× | 12/12 |
| 6 / 1 | 225 → 433 | 18.4 → 13.0 | 68.6 → 17.9 | 100.4 → 28.2 | 1.97× | 12/12 |

In the three-SKU scenario, 705 of 2,880 optimistic commands retried, with
1,925 extra attempts. On one shared SKU, 2,589 of 2,880 retried (89.9%),
and one took 23 attempts. Serialized commands and both uncontended scenarios
recorded zero conflicts. All 23,040 timed commands and 5,760 warmups passed
reconciliation. The [combined results](summary.json) include each paired
ratio in capture order.

The [first run](evidence/summary.json) had extreme solo variability (0.13×
to 3.07×), prompting a [full repeat](repeat/summary.json) on a fresh server.
We retained both runs and every pair. The hot-key median ratio was 2.07×
then 1.68×. The uncontended results do not establish a general advantage.
The [PostgreSQL implementation](https://github.com/cohesivesystems/cohesive/blob/01ded3a067ff43d2459bedd7f8170696aa344db9/rust/src/host/postgres/concurrency.rs)
reuses one transaction for the serialized path. The optimistic path uses
separate pool operations for receipt lookup, state load and publication.
That difference, retry strategy, local Docker scheduling and network latency
all limit extrapolation. This closed-loop test estimates throughput for fixed
callers. It cannot establish sustainable open-loop demand, production tail
latency or an optimal policy for other workloads.

## Protocol

- The only application choice that varies is inventory `concurrency`.
  Both deployments enable `.keyedTransactions`. Optimistic commands race
  on version-checked publication. Serialized commands acquire a per-key
  transaction lock before reading. Both use durable receipts, Read Committed,
  synchronous commits and one six-connection pool on PostgreSQL 17.10.
- [run.py](run.py) freezes sources, deployment digests, environment and schedule
  before timing. Each capture uses one disposable Docker instance and 48 fresh
  databases. Six rounds rotate the four scenarios. Each pair runs back to back,
  alternating which policy starts. The shared server can retain cache effects.
- Each arm starts with six inventory rows of 400 units. Each caller owns a fixed
  SKU by worker number modulo the active key count. The [Rust driver](reserve.rs)
  runs 60 warmups, then releases callers together for 240 timed one-unit
  reservations divided evenly. Each caller waits for a terminal decision
  before its next command. No stockout, business rejection or missing key is expected.
- Only the pinned adapter's exact `entity version conflict` error allows an
  immediate retry on the same occurrence, SKU and input, up to 256 total
  attempts. The public adapter returns strings. Any other error, timeout or
  exhausted budget fails the run. Each trial times barrier release through
  completion. Individual latencies time the first attempt through the final
  response. Percentiles use nearest rank. Setup, seeding, warmup, output
  serialization and database inspection are outside the timed phase.
- After the driver exits, [audit.py](audit.py) checks every expected ID,
  request, receipt, decision, StockReserved event, intermediate balance,
  row version and final stock, including untouched keys. A missing, duplicate
  or incorrect effect invalidates the comparison. Infrastructure and process
  failures interrupt collection separately from behavioral mismatches.
  The compressed [first](evidence/observations.jsonl.gz) and
  [repeat](repeat/observations.jsonl.gz) traces retain all observations.

## Reproduce

Run from this directory. Offline verification needs only Python 3.11+ and
the standard library.

```sh
python3.11 -B -m unittest -v test_concurrency
python3.11 -B summarize.py evidence repeat | diff -u summary.json -
```

For a new capture, use Git, Bash, Rust, the pinned Lean toolchain via elan,
Z3 on PATH and Docker. Point `COHESIVE` to a local clone containing the
pinned commit. The script exports that commit to a new directory and adds
the benchmark entry points only to the temporary copy. It uses the pinned
Cargo lockfile and the SDK's loopback-only PostgreSQL test helper. Collection
used the system Python 3.9.6 interpreter on this Mac. The independent replay
also passed on Python 3.11.

```sh
docker pull postgres:17.10-alpine3.24
work=$(mktemp -d)
bash prepare.sh "$COHESIVE" "$work/build"
python3.11 -B run.py "$work/build" "$work/first"
python3.11 -B run.py "$work/build" "$work/second"
python3.11 -B summarize.py "$work/first" "$work/second"
```

Use separate output paths. The summary refuses partial schedules, repeated
captures, changed benchmark sources and differing manifests. The timed driver
uses four Tokio worker threads. The [manifest](evidence/manifest.json)
records platform, Docker limits, image ID, Rust compiler and binary hashes.
