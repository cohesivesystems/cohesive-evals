# Twelve-input Load Search at 100,000 loads

Recreate these tables with [summary.py](summary.py). See the [method](Benchmark.md) for timing boundaries.

## Original indexes

One initial flat publication per implementation with the extended deadline.

| Implementation | Initial (s) | PostgreSQL execution (s) | WAL (MiB) |
|---|---:|---:|---:|
| Conventional C# | 13.56 | 2.33 | 86.8 |
| Cohesive C# | 12.74 | 2.57 | 91.4 |
| Lean/Rust | 496.92 | 470.55 | 367.8 |

### Rust child acquisition during the first flat publication

PostgreSQL execution seconds across 2,000 calls per table in each run.

| Table | Original indexes (s) | With ordinal indexes (s) |
|---|---:|---:|
| shipments | 149.547 | 0.198 |
| tracking_events | 149.563 | 0.193 |
| dispatch_notes | 149.715 | 0.193 |
| **Total** | **448.825** | **0.584** |

## With supplemental ordinal indexes

Initial publication is a single observation. Replacement and cycle times are medians.
Each cycle contains two moves, four smaller renames and one busiest-key rename.

| Shape | Implementation | Initial (s) | Replacement (s) | Move (ms) | Smaller rename (ms) | Busiest (ms) | Cycle (ms) | All 12 cycles (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| flat | Conventional C# | 14.80 | 12.10 | 3.48 | 22.48 | 21.22 | 119.01 | 1.52 |
| flat | Cohesive C# | 10.51 | 11.49 | 3.20 | 21.97 | 21.41 | 115.98 | 1.51 |
| flat | Lean/Rust | 60.95 | 55.68 | 20.09 | 65.75 | 65.59 | 367.66 | 4.73 |
| skew | Conventional C# | 12.73 | 9.92 | 4.45 | 19.43 | 606.01 | 699.94 | 8.15 |
| skew | Cohesive C# | 11.10 | 9.62 | 5.20 | 18.64 | 502.16 | 610.26 | 7.19 |
| skew | Lean/Rust | 55.57 | 49.17 | 27.36 | 60.26 | 1104.48 | 1500.16 | 18.67 |

### PostgreSQL work

Each column is a separate median of per-replacement or per-cycle sums.
Statement counts include transaction control. Execution time excludes planning.

| Shape | Implementation | Replacement calls | Execution (ms) | WAL (MiB) | Cycle calls | Execution (ms) | WAL (MiB) |
|---|---|---:|---:|---:|---:|---:|---:|
| flat | Conventional C# | 22006.0 | 2048.1 | 163.9 | 208.0 | 34.9 | 0.9 |
| flat | Cohesive C# | 26017.0 | 2687.2 | 168.5 | 288.0 | 33.3 | 0.9 |
| flat | Lean/Rust | 30011.0 | 39400.9 | 531.6 | 321.0 | 115.2 | 1.0 |
| skew | Conventional C# | 22006.0 | 1805.2 | 163.2 | 840.0 | 160.5 | 4.5 |
| skew | Cohesive C# | 26017.0 | 2428.6 | 167.8 | 1157.0 | 158.5 | 4.7 |
| skew | Lean/Rust | 30011.0 | 34405.7 | 530.7 | 1269.0 | 536.9 | 4.7 |

### Lean/Rust replacement costs

Median PostgreSQL execution time for two statements in each replacement.

| Shape | Reconcile lookup dependencies (s) | Retire previous generation (s) |
|---|---:|---:|
| flat | 35.82 | 0.97 |
| skew | 31.20 | 0.88 |
