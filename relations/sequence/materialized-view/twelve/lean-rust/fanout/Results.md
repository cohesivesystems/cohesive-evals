# High-fanout Load Search at 100,000 loads

All times are milliseconds except replacement in seconds. Each session includes both
C# controls. Busiest is the median of 12 renames. The slowest of 12 is shown separately.
See the [protocol](README.md) for the workload and comparison limits.

| Policy | Shape | Session | Implementation | Busiest | Max | Other rename | Move | Cycle | Replace (s) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| grouped | flat | Before | Conventional C# | 21.94 | 32.22 | 22.43 | 3.40 | 120.72 | 12.47 |
| grouped | flat | Before | Cohesive C# | 23.19 | 28.74 | 23.11 | 3.56 | 126.10 | 11.85 |
| grouped | flat | Before | Lean/Rust | 39.61 | 47.93 | 38.96 | 4.13 | 203.76 | 18.43 |
| grouped | flat | After | Conventional C# | 23.89 | 30.67 | 23.53 | 3.69 | 127.77 | 11.84 |
| grouped | flat | After | Cohesive C# | 22.55 | 26.71 | 21.32 | 4.05 | 119.87 | 10.59 |
| grouped | flat | After | Lean/Rust | 26.54 | 30.38 | 24.90 | 4.05 | 136.32 | 17.95 |
| grouped | skew | Before | Conventional C# | 407.10 | 442.34 | 15.33 | 3.27 | 472.24 | 10.21 |
| grouped | skew | Before | Cohesive C# | 385.54 | 466.75 | 13.98 | 3.44 | 441.75 | 9.80 |
| grouped | skew | Before | Lean/Rust | 491.21 | 560.88 | 27.84 | 3.78 | 608.78 | 17.10 |
| grouped | skew | After | Conventional C# | 423.48 | 478.15 | 16.11 | 3.65 | 493.30 | 10.80 |
| grouped | skew | After | Cohesive C# | 385.45 | 560.59 | 14.36 | 3.58 | 451.37 | 9.54 |
| grouped | skew | After | Lean/Rust | 421.69 | 501.51 | 16.44 | 3.93 | 494.65 | 17.89 |
| indexed | flat | Before | Conventional C# | 22.07 | 23.61 | 21.65 | 3.12 | 116.62 | 9.28 |
| indexed | flat | Before | Cohesive C# | 21.02 | 24.15 | 21.78 | 3.20 | 116.02 | 8.95 |
| indexed | flat | Before | Lean/Rust | 24.07 | 27.78 | 24.11 | 3.91 | 133.03 | 9.40 |
| indexed | flat | After | Conventional C# | 25.36 | 183.67 | 23.79 | 3.63 | 126.23 | 12.96 |
| indexed | flat | After | Cohesive C# | 24.85 | 31.35 | 23.41 | 3.89 | 126.58 | 11.77 |
| indexed | flat | After | Lean/Rust | 27.00 | 36.19 | 25.88 | 4.19 | 138.81 | 11.83 |
| indexed | skew | Before | Conventional C# | 497.26 | 618.63 | 17.68 | 4.29 | 586.62 | 9.14 |
| indexed | skew | Before | Cohesive C# | 424.81 | 547.52 | 16.39 | 4.42 | 499.28 | 9.16 |
| indexed | skew | Before | Lean/Rust | 439.47 | 506.48 | 20.20 | 4.65 | 538.27 | 9.97 |
| indexed | skew | After | Conventional C# | 420.00 | 486.67 | 15.78 | 3.49 | 492.50 | 11.39 |
| indexed | skew | After | Cohesive C# | 373.49 | 416.65 | 14.06 | 3.32 | 435.78 | 9.72 |
| indexed | skew | After | Lean/Rust | 382.21 | 450.28 | 17.81 | 4.07 | 456.80 | 10.35 |

## Lean/Rust PostgreSQL work per busiest rename

Median top-level write calls and execution time from pg_stat_statements. One compound
statement includes both documents and dependencies. Execution times exclude network waits.

| Policy | Shape | Session | Owners | Pages | Write calls | Writes (ms) |
|---|---|---|---:|---:|---:|---:|
| grouped | flat | Before | 200 | 4 | 8 | 3.90 |
| grouped | flat | After | 200 | 4 | 4 | 4.05 |
| grouped | skew | Before | 4,451 | 90 | 180 | 75.44 |
| grouped | skew | After | 4,451 | 90 | 90 | 81.84 |
| indexed | flat | Before | 200 | 4 | 4 | 2.32 |
| indexed | flat | After | 200 | 4 | 4 | 2.44 |
| indexed | skew | Before | 4,451 | 90 | 90 | 52.54 |
| indexed | skew | After | 4,451 | 90 | 90 | 47.57 |

## Grouped owner discovery in separate logging runs

Median PostgreSQL execute durations summed per busiest rename. Before uses keyset SELECTs.
After includes DECLARE and every FETCH. Both count the terminal empty page.

| Shape | Session | Owners | Declarations | Owner reads | Discovery (ms) |
|---|---|---:|---:|---:|---:|
| flat | Before | 200 | 0 | 5 | 11.630 |
| flat | After | 200 | 1 | 5 | 0.379 |
| skew | Before | 4,451 | 0 | 91 | 76.814 |
| skew | After | 4,451 | 1 | 91 | 10.154 |
