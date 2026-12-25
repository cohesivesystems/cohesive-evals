# Load Search with 100,000 loads

Each session includes both C# controls. The edge session is the [previous run](../dependencies/README.md).
See the [method](README.md) for assumptions and timing boundaries.

| Data | Session | Implementation | First (s) | Replace (s) | Replace WAL (MiB) | Move (ms) | Busiest (ms) | Cycle (ms) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| flat | edges | Conventional C# | 14.04 | 11.46 | 163.86 | 3.90 | 24.72 | 131.56 |
| flat | edges | Cohesive C# | 14.55 | 11.86 | 168.47 | 3.62 | 22.61 | 121.74 |
| flat | edges | Lean/Rust | 32.19 | 26.70 | 473.15 | 21.69 | 68.69 | 390.75 |
| flat | indexed | Conventional C# | 16.84 | 10.38 | 165.28 | 4.27 | 28.31 | 150.79 |
| flat | indexed | Cohesive C# | 15.45 | 9.15 | 169.86 | 4.16 | 25.39 | 135.67 |
| flat | indexed | Lean/Rust | 16.37 | 15.90 | 160.19 | 24.13 | 60.43 | 344.46 |
| flat | grouped | Conventional C# | 16.82 | 14.68 | 165.26 | 3.62 | 23.24 | 128.49 |
| flat | grouped | Cohesive C# | 12.36 | 12.78 | 168.48 | 4.12 | 25.98 | 133.70 |
| flat | grouped | Lean/Rust | 21.05 | 27.17 | 874.79 | 23.80 | 72.90 | 407.74 |
| skew | edges | Conventional C# | 10.67 | 9.70 | 161.84 | 3.69 | 444.18 | 524.11 |
| skew | edges | Cohesive C# | 9.91 | 10.69 | 169.21 | 4.10 | 406.72 | 477.71 |
| skew | edges | Lean/Rust | 27.99 | 24.98 | 485.96 | 22.28 | 1024.42 | 1292.85 |
| skew | indexed | Conventional C# | 11.32 | 9.41 | 164.21 | 5.26 | 537.64 | 639.75 |
| skew | indexed | Cohesive C# | 10.55 | 9.76 | 132.75 | 4.81 | 490.60 | 571.17 |
| skew | indexed | Lean/Rust | 18.67 | 15.39 | 159.54 | 24.92 | 733.23 | 981.35 |
| skew | grouped | Conventional C# | 16.52 | 14.06 | 163.23 | 6.52 | 687.61 | 809.42 |
| skew | grouped | Cohesive C# | 11.07 | 10.94 | 167.82 | 6.27 | 649.16 | 778.18 |
| skew | grouped | Lean/Rust | 22.70 | 28.24 | 769.68 | 36.60 | 1212.59 | 1624.97 |

## Lean/Rust replacement statements

Each column is a median over four replacements. The retirement statement deletes one
generation. Its execution time and WAL include cascades. Indexed routing issued no
dependency writes. The table omits setup, acquisition, checkpoint and verification work.

| Data | Session | Statement | Calls | Rows | Plan (ms) | Execution (s) | WAL (MiB) |
|---|---|---|---:|---:|---:|---:|---:|
| flat | edges | documents | 2,000 | 100,000 | 0.19 | 0.627 | 84.70 |
| flat | edges | edges | 2,000 | 800,000 | 0.13 | 7.869 | 225.04 |
| flat | edges | retire | 1 | 1 | 0.41 | 1.008 | 162.77 |
| flat | indexed | documents | 2,000 | 100,000 | 0.16 | 0.827 | 84.70 |
| flat | indexed | retire | 1 | 1 | 0.31 | 0.713 | 74.86 |
| flat | grouped | documents | 2,000 | 100,000 | 0.16 | 0.679 | 84.72 |
| flat | grouped | grouped | 2,000 | 100,000 | 1.03 | 5.171 | 682.19 |
| flat | grouped | retire | 1 | 1 | 0.93 | 1.439 | 107.19 |
| skew | edges | documents | 2,000 | 100,000 | 0.20 | 0.672 | 84.42 |
| skew | edges | edges | 2,000 | 800,000 | 0.14 | 7.316 | 237.94 |
| skew | edges | retire | 1 | 1 | 0.99 | 1.043 | 162.41 |
| skew | indexed | documents | 2,000 | 100,000 | 0.16 | 1.048 | 84.41 |
| skew | indexed | retire | 1 | 1 | 0.29 | 0.631 | 74.49 |
| skew | grouped | documents | 2,000 | 100,000 | 0.22 | 0.812 | 84.44 |
| skew | grouped | grouped | 2,000 | 100,000 | 1.19 | 5.159 | 577.83 |
| skew | grouped | retire | 1 | 1 | 0.21 | 1.587 | 106.72 |
