# Grouped All and prepared mappings

The [typed query](PickList.cs) uses the [published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-0a75de4c). It groups by order and priority, keeps groups where every SKU demand row matched sufficient stock, orders by descending priority then ascending order ID and takes 50. The left join compares the matched SKU to the required SKU to produce a definite coverage flag, including for a missing stock row. An order with no reservations produces no group.

Warehouse declares the three read mappings once. Prepare selects demanded fields for this query and retains the existing ordering, collation and numeric evidence. The generated [SQL](compiled.sql) contains BOOL_AND.

All 163 isolated page checks passed per scale. The frozen SQL and typed query both used the pick_queue index in each of the 24 paired plans. They each examined 50 candidates initially and 58 under shortage. All six measured trials passed.

| Orders | Run | GET p99 ms | Visibility p99 ms | Final pages ms | DB CPU ms/write | App CPU ms/write | Buffer hits/write |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 1 | 6.1 | 5.1 | 33.3 | 11.33 | 5.03 | 1206.6 |
| 100,000 | 2 | 6.3 | 5.4 | 44.3 | 11.61 | 5.03 | 1207.0 |
| 100,000 | 3 | 6.4 | 4.9 | 115.6 | 11.62 | 5.25 | 1205.6 |
| 1,000,000 | 1 | 6.4 | 5.2 | 106.3 | 11.59 | 5.21 | 1207.0 |
| 1,000,000 | 2 | 6.4 | 4.8 | 44.8 | 11.51 | 5.30 | 1206.7 |
| 1,000,000 | 3 | 6.5 | 5.5 | 40.1 | 11.65 | 5.26 | 1206.0 |

Median work per write at 1M relative to 100k was 1.00× for database CPU, 1.05× for application CPU and 1.00× for buffer accesses. Each run scheduled 19,200 foreground reads and 6,000 writes in 600 seconds. The independent raw-sample audit checked page hashes, completeness and the reported p99s. Host scheduling lag, missed deadlines, RSS and buffer reads are in [the per-run evidence](evidence/summary.json).

The [original SQL workload](../../RESULTS.md) and [previous ranked replay](../ranked/README.md) retain their original results. Only the query plans for the SQL baseline were recaptured on these fresh databases.

To reproduce from the repository root, use the [replay commands](../README.md) with `--linq` on the build and `--require-ranked` on the analysis. Use fresh output directories.
