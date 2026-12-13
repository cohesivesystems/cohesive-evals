# Streaming a parent selected by its full key

**Use the decoder-only variant when managed allocation is the constraint.** It used about 20% less memory per prepared 512-child request than conventional C# and retained the flat query. Conventional C# still had the lowest latency for large orders. Leave the default unchanged pending a native PostgreSQL comparison.

## What the compiler can establish

The entity mapping declares a primary key on partition and identity. The Order Details filter fixes both values by conjunction, and the two relationship traversals preserve the root binding. One order can produce many child rows, but every row has the same order ID and status. The SDK checks the canonical assignments for every parent field. It requires a direct read from the root and requires the exposed identity to be the mapped key.

This proof depends on the database enforcing the declared key. Preparation does no catalog I/O. The benchmark initializes and validates the mapped schema. A missing partition constraint, disjunctive filter, unrelated equality or dependent parent slot rules out the optimization. Finite provider byte budgets also keep the ordinary reader. Child sorting, duplicate checks, presence flags, the complete-result row limit and JSON serialization remain in the existing reader.

| Reader | Physical query and decoder |
|---|---|
| Conventional | Handwritten C# and SQL |
| Flat | Existing direct Web JSON reader with repeated parent checks |
| Grouped | [Previous experiment](../factor/README.md) with aligned child arrays and grouping by every parent field |
| Decode once | `PrepareKeyedWebJson(omitRepeatedFields: false)` keeps the flat SQL and reads parent values only on the first row |
| Header | `PrepareKeyedWebJson(omitRepeatedFields: true)` uses the same proof and emits SQL NULL for subsequent parent fields using an unordered row number |

The header plan keeps one result row per child. A continuation still has the two four-byte PostgreSQL field lengths. For 512 children the omitted payload is exactly 511 copies of the four-byte ID and nine-byte status, saving 6,643 of 40,960 DataRow bytes. The reader checks that the first row has the identity and all remaining rows have a null marker. It reuses the parent values when an incomplete child needs the ordinary decoder.

## Results

Each pair shows the first and second trial, in order. Result bytes were identical across trials.

### 512 children

| Npgsql | Reader | HTTP µs | Service CPU µs | Allocated KiB | Result bytes |
|---|---|---:|---:|---:|---:|
| Auto-prepare | Conventional | 472 / 460 | 845 / 748 | 126.9 / 126.7 | 35,840 |
| Auto-prepare | Flat | 547 / 543 | 909 / 858 | 137.1 / 137.1 | 40,960 |
| Auto-prepare | Grouped | 925 / 882 | 699 / 629 | 119.4 / 119.4 | 26,796 |
| Auto-prepare | Decode once | 565 / 542 | 893 / 877 | 101.2 / 101.2 | 40,960 |
| Auto-prepare | Header | 626 / 612 | 980 / 859 | 102.8 / 101.2 | 34,317 |
| Default | Conventional | 537 / 605 | 897 / 986 | 126.9 / 127.1 | 35,840 |
| Default | Flat | 716 / 808 | 1,026 / 1,143 | 137.5 / 137.5 | 40,960 |
| Default | Grouped | 1,152 / 1,357 | 776 / 1,049 | 119.6 / 119.6 | 26,796 |
| Default | Decode once | 714 / 920 | 998 / 1,221 | 101.6 / 101.6 | 40,960 |
| Default | Header | 812 / 1,008 | 1,003 / 1,234 | 101.4 / 101.5 | 34,317 |

For prepared reads the decoder-only strategy saved about 36 KiB per request over flat JSON. Both trials show a 26% reduction, consistent with avoiding 511 repeated pairs of ID and status strings. The unchanged query and reduced allocation did not produce a repeatable latency or service CPU gain.

The plan replay measured 238 / 224 µs for flat SQL, 366 / 410 µs for the header and 804 / 575 µs for grouping. The header plan adds a WindowAgg above the bounded query. It eliminates the grouping sort, but the window still has a cost. The decoder-only variant uses the identical flat SQL and bindings.

### 8 children

| Npgsql | Reader | HTTP µs | Service CPU µs | Allocated KiB | Result bytes |
|---|---|---:|---:|---:|---:|
| Auto-prepare | Conventional | 181 / 153 | 364 / 308 | 6.6 / 6.6 | 576 |
| Auto-prepare | Flat | 170 / 167 | 379 / 348 | 10.3 / 10.3 | 656 |
| Auto-prepare | Grouped | 193 / 183 | 425 / 378 | 10.4 / 10.3 | 597 |
| Auto-prepare | Decode once | 170 / 166 | 386 / 347 | 9.8 / 9.8 | 656 |
| Auto-prepare | Header | 174 / 169 | 398 / 352 | 9.8 / 9.9 | 558 |
| Default | Conventional | 232 / 272 | 411 / 465 | 6.8 / 6.7 | 576 |
| Default | Flat | 340 / 390 | 490 / 570 | 10.6 / 10.6 | 656 |
| Default | Grouped | 415 / 504 | 498 / 607 | 10.5 / 10.6 | 597 |
| Default | Decode once | 326 / 381 | 471 / 542 | 10.1 / 10.2 | 656 |
| Default | Header | 368 / 402 | 512 / 551 | 9.9 / 9.9 | 558 |


## Measurement and verification

Two independent trials on an arm64 Mac used PGlite 0.6.3, PostgreSQL 19 on WebAssembly in separate Node processes. [Native PostgreSQL access](../cpu/README.md) remains unresolved. The results describe this loopback workload. They do not predict production latency, network savings at a particular RTT, or maximum concurrent throughput.

Each trial started five fresh Kestrel services per Npgsql mode. All four Cohesive hosts used the same binaries, [startup controls](keyed.patch), indexed layout and seed. Each service handled 3,000 warmup requests followed by ten batches of 300 per size. The harness rotates and reverses the order over two complete cycles. It checks every status and body against responses verified with independent expectations. All 120,000 timed calls across the two trials matched.

HTTP numbers use the median of the ten batch medians. Individual batches slowed sharply during the first trial. The mean of batch medians used in the earlier report and the full range remain in both summaries. Application CPU sums all service threads and excludes the client and database. CPU and managed allocations use process deltas over all batches. One untimed capture per size counts DataRow bytes of the final SELECT, excluding connection reset traffic. Separate EXPLAIN ANALYZE replays use the captured prepared statements and report the median of 24 executions after capturing one example plan.

The [guard](evidence/first/guard/checked.json) verifies the keyed reader without canonical fallback, 1,025 children, transaction reads, logical row rejection and finite-byte rejection. All five services matched at the [HTTP byte boundaries](evidence/first/boundaries/checked.json). In the raw evidence `direct` names the header plan, and `decode` names the unchanged-SQL variant.

[First summary](evidence/first/summary.json) · [Second summary](evidence/second/summary.json) · [First plans](evidence/first/plans.json) · [Second plans](evidence/second/plans.json)

## Reproduce

Run from the evaluation checkout with .NET 10, Python 3.13, Node and the [development SDK](evidence/first/sdk.json) at `COHESIVE_SDK`.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe:$probe/cpu"
for trial in first second; do
  python3.13 -B "$probe/factor/compare_factor.py" "$probe/keyed/evidence/$trial" --verify
done
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --keyed --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine pglite
python3.13 -B limits.py conditions boundaries --engine pglite
for trial in first second; do
  python3.13 -B compare_factor.py "$trial" --engine pglite
  python3.13 -B compare_factor.py "$trial" --verify
done
```
