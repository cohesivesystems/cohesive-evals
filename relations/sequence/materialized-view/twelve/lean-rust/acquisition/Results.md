# Twelve-input Load Search with 100,000 loads

Each run includes both C# controls. First publication is one observation. Other values
are medians. See the [protocol](README.md) for the comparison and timing boundaries.

| Strategy | Shape | Run | Implementation | First (s) | Replace (s) | Replace WAL (MiB) | Move (ms) | Busy (ms) | Cycle (ms) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| indexed | flat | Before | Conventional C# | 16.84 | 10.38 | 165.28 | 4.27 | 28.31 | 150.79 |
| indexed | flat | Before | Cohesive C# | 15.45 | 9.15 | 169.86 | 4.16 | 25.39 | 135.67 |
| indexed | flat | Before | Lean/Rust | 16.37 | 15.90 | 160.19 | 24.13 | 60.43 | 344.46 |
| indexed | flat | After | Conventional C# | 14.10 | 13.81 | 163.88 | 4.76 | 42.27 | 203.56 |
| indexed | flat | After | Cohesive C# | 13.30 | 12.20 | 169.85 | 5.12 | 51.00 | 206.27 |
| indexed | flat | After | Lean/Rust | 12.26 | 12.86 | 160.19 | 23.92 | 62.20 | 354.81 |
| indexed | skew | Before | Conventional C# | 11.32 | 9.41 | 164.21 | 5.26 | 537.64 | 639.75 |
| indexed | skew | Before | Cohesive C# | 10.55 | 9.76 | 132.75 | 4.81 | 490.60 | 571.17 |
| indexed | skew | Before | Lean/Rust | 18.67 | 15.39 | 159.54 | 24.92 | 733.23 | 981.35 |
| indexed | skew | After | Conventional C# | 14.51 | 11.74 | 163.22 | 3.57 | 405.41 | 469.53 |
| indexed | skew | After | Cohesive C# | 11.16 | 11.44 | 132.73 | 3.37 | 367.59 | 428.22 |
| indexed | skew | After | Lean/Rust | 13.25 | 11.71 | 159.54 | 18.56 | 404.24 | 565.87 |
| grouped | flat | Before | Conventional C# | 16.82 | 14.68 | 165.26 | 3.62 | 23.24 | 128.49 |
| grouped | flat | Before | Cohesive C# | 12.36 | 12.78 | 168.48 | 4.12 | 25.98 | 133.70 |
| grouped | flat | Before | Lean/Rust | 21.05 | 27.17 | 874.79 | 23.80 | 72.90 | 407.74 |
| grouped | flat | After | Conventional C# | 10.37 | 10.29 | 163.88 | 3.39 | 22.16 | 119.12 |
| grouped | flat | After | Cohesive C# | 9.62 | 10.25 | 168.46 | 3.60 | 22.59 | 120.46 |
| grouped | flat | After | Lean/Rust | 14.85 | 17.19 | 874.53 | 17.60 | 57.82 | 320.77 |
| grouped | skew | Before | Conventional C# | 16.52 | 14.06 | 163.23 | 6.52 | 687.61 | 809.42 |
| grouped | skew | Before | Cohesive C# | 11.07 | 10.94 | 167.82 | 6.27 | 649.16 | 778.18 |
| grouped | skew | Before | Lean/Rust | 22.70 | 28.24 | 769.68 | 36.60 | 1212.59 | 1624.97 |
| grouped | skew | After | Conventional C# | 11.16 | 9.47 | 164.61 | 3.84 | 443.37 | 513.47 |
| grouped | skew | After | Cohesive C# | 10.22 | 9.21 | 167.84 | 3.74 | 448.77 | 528.30 |
| grouped | skew | After | Lean/Rust | 14.12 | 17.75 | 770.00 | 20.73 | 495.07 | 764.24 |

## Lean/Rust PostgreSQL acquisition per replacement

Only the child and lookup SELECT statements are counted. The root scan,
MongoDB operations, reverse seeks, writes and transaction control are excluded.
Server execution time excludes client round trips and projection work.

| Strategy | Shape | Run | Calls | Rows | PostgreSQL execution (s) |
|---|---|---|---:|---:|---:|
| indexed | flat | Before | 16,000 | 1,105,898 | 1.239 |
| indexed | flat | After | 4,000 | 1,105,898 | 1.478 |
| indexed | skew | Before | 16,000 | 1,094,324 | 1.229 |
| indexed | skew | After | 4,000 | 1,094,324 | 1.369 |
| grouped | flat | Before | 16,000 | 1,105,898 | 1.495 |
| grouped | flat | After | 4,000 | 1,105,898 | 1.341 |
| grouped | skew | Before | 16,000 | 1,094,324 | 1.427 |
| grouped | skew | After | 4,000 | 1,094,324 | 1.359 |
