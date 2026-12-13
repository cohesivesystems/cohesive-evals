# Indexing the Order Details inverse traversal

Prepared HTTP latency for eight reservations fell from 2.60 ms to 0.41 ms with a B-tree on the child order ID. Conventional C# with the equivalent index took 0.20 ms. This test uses PGlite 0.6.3 (PostgreSQL 19 on WebAssembly), Kestrel and Npgsql on loopback. Native PostgreSQL, concurrent throughput, storage and write costs remain unmeasured.

## Measured HTTP latency

Mean of 12 round medians, in microseconds. Speedups compare each application with its own unindexed case. [Raw prepared runs](evidence/prepared.json), [default runs](evidence/default.json) and [summary](evidence/summary.json) use direct for the fused Cohesive reader.

| Mode | Reservations | Cohesive scan | Indexed | Speedup | Conventional scan | Indexed | Speedup |
|---|---:|---:|---:|---:|---:|---:|---:|
| Auto-prepare | 8 | 2,596 | 410 | 6.33× | 1,672 | 204 | 8.19× |
| Auto-prepare | 512 | 4,018 | 1,886 | 2.13× | 1,981 | 673 | 2.94× |
| Default | 8 | 1,612 | 398 | 4.06× | 1,714 | 266 | 6.45× |
| Default | 512 | 1,995 | 1,438 | 1.39× | 1,967 | 761 | 2.59× |

The [typed schema declaration](direct.patch) and [conventional DDL](conventional.patch) apply only to disposable builds. Both produced a non-unique B-tree on order_id with C collation. The database helper cloned eight reservations for each of 4,096 background orders and interleaved all 35,805 reservations by identifier hash. Eight and 512 rows represent 0.022% and 1.43% of the table. This fixture also expands the parent table, so use within-run ratios when comparing layouts.

Each mode used fresh hosts. Each host kept the same connection through indexed, scan, scan and indexed blocks. The first index came from application setup. The helper dropped it and finally rebuilt it. After warmup each block alternated endpoint and case order over six rounds of 30 serialized requests per case and service. All 2,880 timed statuses and bodies matched. Untimed checks also covered missing, empty, Unicode, 1,000 and 1,001 child cases. DDL and EXPLAIN ran outside timing. Prepared plans use EXPLAIN EXECUTE on the live Npgsql statement. Default plans replay the captured SQL with typed parameters.

## Why the gap persists

In the first indexed prepared block both plans estimated nine reservations for the 512-row case and used the child index. Conventional C# used an orders index scan and hashed inventory once. Cohesive scanned 4,103 orders and probed inventory 512 times. The indexed Cohesive default plan used an orders index scan and a hash join.

[Four diagnostic generic plans](evidence/alternatives.json) on a separate indexed host vary only the two root comparisons and the representation of the same 2,147,483,647 row limit.

| Root comparison | Bound | Orders | Inventory |
|---|---|---|---|
| IS NOT DISTINCT FROM | Parameter | Sequential scan | 512 index probes |
| IS NOT DISTINCT FROM | Literal | Sequential scan | 512 index probes |
| Equality | Parameter | Index scan | Materialized nested loop |
| Equality | Literal | Index scan | Hash join |

These plans establish a candidate optimization. They provide no HTTP timings for the rewritten queries. Require proof that the root comparisons preserve null semantics and that the bound is fixed before changing production lowering. The SDK change in this experiment adds an explicit physical declaration only. The compiler does not automatically create an index for every relationship.

## Reproduce

Run from the evaluation checkout with COHESIVE_SDK pointing at the development tree recorded in [sdk.json](evidence/sdk.json).

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe:$probe/sql"
python3.13 -B "$probe/indexes/measure.py" --verify "$probe/indexes/evidence"
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --indexes --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B measure.py
python3.13 -B diagnose.py
```
