# Indexed Load Search at 100,000 loads

Each run covers all three implementations. The first build is a single observation.
Replacement values are medians of four builds. Cycle values are medians of twelve
seven-delivery cycles. See the [method and interpretation](README.md).

| Shape | Run | Implementation | First (s) | Replace (s) | Replace WAL (MiB) | Move (ms) | Busiest (ms) | Cycle (ms) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| flat | Before | Conventional C# | 14.80 | 12.10 | 163.88 | 3.48 | 21.22 | 119.01 |
| flat | Before | Cohesive C# | 10.51 | 11.49 | 168.45 | 3.20 | 21.41 | 115.98 |
| flat | Before | Lean/Rust | 60.95 | 55.68 | 531.64 | 20.09 | 65.59 | 367.66 |
| flat | After | Conventional C# | 14.04 | 11.46 | 163.86 | 3.90 | 24.72 | 131.56 |
| flat | After | Cohesive C# | 14.55 | 11.86 | 168.47 | 3.62 | 22.61 | 121.74 |
| flat | After | Lean/Rust | 32.19 | 26.70 | 473.15 | 21.69 | 68.69 | 390.75 |
| skew | Before | Conventional C# | 12.73 | 9.92 | 163.22 | 4.45 | 606.01 | 699.94 |
| skew | Before | Cohesive C# | 11.10 | 9.62 | 167.82 | 5.20 | 502.16 | 610.26 |
| skew | Before | Lean/Rust | 55.57 | 49.17 | 530.67 | 27.36 | 1104.48 | 1500.16 |
| skew | After | Conventional C# | 10.67 | 9.70 | 161.84 | 3.69 | 444.18 | 524.11 |
| skew | After | Cohesive C# | 9.91 | 10.69 | 169.21 | 4.10 | 406.72 | 477.71 |
| skew | After | Lean/Rust | 27.99 | 24.98 | 485.96 | 22.28 | 1024.42 | 1292.85 |

## PostgreSQL statements in Lean/Rust

Counters come from top-level statements. The retirement row count covers generation
records only. Execution time and WAL include cascading document and dependency deletes.
The first build has no old generation. Each replacement counter is a separate median.

| Shape | Run | Statement | Phase | Calls | Rows | Planning (ms) | Execution (s) | WAL (MiB) |
|---|---|---|---|---:|---:|---:|---:|---:|
| flat | Before | Documents | First | 2,000 | 100,000 | 0.26 | 1.397 | 89.27 |
| flat | Before | Documents | Replace | 2,000 | 100,000 | 0.20 | 1.085 | 89.30 |
| flat | Before | Dependencies | First | 2,000 | 800,000 | 2.00 | 40.966 | 283.62 |
| flat | Before | Dependencies | Replace | 2,000 | 800,000 | 174.61 | 35.821 | 278.93 |
| flat | Before | Retirement | First | 1 | 0 | 0.09 | 0.000 | 0.00 |
| flat | Before | Retirement | Replace | 1 | 1 | 0.25 | 0.967 | 162.77 |
| flat | After | Documents | First | 2,000 | 100,000 | 0.23 | 1.199 | 84.67 |
| flat | After | Documents | Replace | 2,000 | 100,000 | 0.19 | 0.627 | 84.70 |
| flat | After | Dependencies | First | 2,000 | 800,000 | 0.20 | 8.205 | 224.60 |
| flat | After | Dependencies | Replace | 2,000 | 800,000 | 0.13 | 7.869 | 225.04 |
| flat | After | Retirement | First | 1 | 0 | 0.30 | 0.000 | 0.00 |
| flat | After | Retirement | Replace | 1 | 1 | 0.41 | 1.008 | 162.77 |
| skew | Before | Documents | First | 2,000 | 100,000 | 0.21 | 1.358 | 88.99 |
| skew | Before | Documents | Replace | 2,000 | 100,000 | 0.20 | 1.010 | 89.00 |
| skew | Before | Dependencies | First | 2,000 | 800,000 | 1.70 | 35.522 | 276.76 |
| skew | Before | Dependencies | Replace | 2,000 | 800,000 | 139.67 | 31.195 | 278.62 |
| skew | Before | Retirement | First | 1 | 0 | 0.10 | 0.000 | 0.00 |
| skew | Before | Retirement | Replace | 1 | 1 | 0.25 | 0.880 | 162.41 |
| skew | After | Documents | First | 2,000 | 100,000 | 0.17 | 1.145 | 84.41 |
| skew | After | Documents | Replace | 2,000 | 100,000 | 0.20 | 0.672 | 84.42 |
| skew | After | Dependencies | First | 2,000 | 800,000 | 0.09 | 7.954 | 236.95 |
| skew | After | Dependencies | Replace | 2,000 | 800,000 | 0.14 | 7.316 | 237.94 |
| skew | After | Retirement | First | 1 | 0 | 0.73 | 0.000 | 0.00 |
| skew | After | Retirement | Replace | 1 | 1 | 0.99 | 1.043 | 162.41 |
