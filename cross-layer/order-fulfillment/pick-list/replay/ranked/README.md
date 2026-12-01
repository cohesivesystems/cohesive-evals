# Ranked compiler replay

The same [typed query](../PickList.cs) passed all 163 isolated page checks at each scale and all six measured trials with [SDK f61ed5b4](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f61ed5b4). The frozen SQL, fixture, page hashes, workload and G0 typed replay are retained at eval revision `202bb37`. The new host uses the released SDK for compilation and request binding.

Each of the 24 paired plans used an index-only scan on `pick_queue`. The SQL and typed queries visited 50 orders initially and 58 under shortage, where eight high-priority orders were skipped to fill the page. The compiled relation still groups each candidate’s reservations by SKU. The limit no longer waits for a sort across all eligible orders.

| Orders | Run | GET p99 ms | Visibility p99 ms | Final pages ms | DB CPU ms/write | App CPU ms/write | Buffer hits/write |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 1 | 6.4 | 5.0 | 105.6 | 11.23 | 4.79 | 1207.2 |
| 100,000 | 2 | 5.3 | 4.6 | 60.6 | 10.94 | 4.00 | 1206.8 |
| 100,000 | 3 | 5.2 | 4.6 | 57.0 | 10.75 | 3.97 | 1206.2 |
| 1,000,000 | 1 | 5.3 | 4.6 | 80.6 | 10.71 | 3.97 | 1205.6 |
| 1,000,000 | 2 | 5.3 | 4.6 | 32.0 | 10.87 | 3.96 | 1206.3 |
| 1,000,000 | 3 | 5.3 | 4.6 | 54.0 | 11.03 | 3.96 | 1206.0 |

Median work per write at 1M relative to 100k was 0.99× for database CPU, 0.99× for application CPU and 1.00× for buffer accesses. Each run scheduled 19,200 foreground reads and 6,000 writes in 600 seconds. The independent raw-sample audit checked page hashes, completeness and the reported p99s. Host scheduling lag, missed deadlines, RSS and buffer reads are in [the per-run evidence](evidence/summary.json).

The [handwritten SQL workload results](../../RESULTS.md) are the original frozen measurements. Its query plans were captured again on each replay database. The [first typed replay](../RESULTS.md) passed the page checks but failed all six load trials. An intermediate SDK (`cfd6fc27`) exposed an ordered index path on a vacuumed development fixture but chose a bitmap scan and sorted 100 or 92 rows on a fresh 100k database. That trial was stopped at plan inspection. The published correction applies the requested order at the page boundary.

To reproduce, use the [replay commands](../README.md) with `--ranked` on the build and `--require-ranked` on the analysis. Use fresh output directories.
