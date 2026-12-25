# Incremental Load Search at 100,000 loads

Client medians in milliseconds except replacement in seconds. Each row uses 24 moves,
48 other renames, 12 busiest renames, 12 cycles and four replacements. Each session
includes both C# controls. See the [protocol and limitations](README.md).

| Policy | Shape | Session | Implementation | Move | Other rename | Busiest | Cycle | Replace (s) |
|---|---|---|---|---:|---:|---:|---:|---:|
| indexed | flat | Before | Conventional C# | 4.76 | 34.02 | 42.27 | 203.56 | 13.81 |
| indexed | flat | Before | Cohesive C# | 5.12 | 30.25 | 51.00 | 206.27 | 12.20 |
| indexed | flat | Before | Lean/Rust | 23.92 | 55.65 | 62.20 | 354.81 | 12.86 |
| indexed | flat | After | Conventional C# | 3.12 | 21.65 | 22.07 | 116.62 | 9.28 |
| indexed | flat | After | Cohesive C# | 3.20 | 21.78 | 21.02 | 116.02 | 8.95 |
| indexed | flat | After | Lean/Rust | 3.91 | 24.11 | 24.07 | 133.03 | 9.40 |
| indexed | skew | Before | Conventional C# | 3.57 | 14.93 | 405.41 | 469.53 | 11.74 |
| indexed | skew | Before | Cohesive C# | 3.37 | 13.95 | 367.59 | 428.22 | 11.44 |
| indexed | skew | Before | Lean/Rust | 18.56 | 31.27 | 404.24 | 565.87 | 11.71 |
| indexed | skew | After | Conventional C# | 4.29 | 17.68 | 497.26 | 586.62 | 9.14 |
| indexed | skew | After | Cohesive C# | 4.42 | 16.39 | 424.81 | 499.28 | 9.16 |
| indexed | skew | After | Lean/Rust | 4.65 | 20.20 | 439.47 | 538.27 | 9.97 |
| grouped | flat | Before | Conventional C# | 3.39 | 22.34 | 22.16 | 119.12 | 10.29 |
| grouped | flat | Before | Cohesive C# | 3.60 | 22.80 | 22.59 | 120.46 | 10.25 |
| grouped | flat | Before | Lean/Rust | 17.60 | 55.65 | 57.82 | 320.77 | 17.19 |
| grouped | flat | After | Conventional C# | 3.40 | 22.43 | 21.94 | 120.72 | 12.47 |
| grouped | flat | After | Cohesive C# | 3.56 | 23.11 | 23.19 | 126.10 | 11.85 |
| grouped | flat | After | Lean/Rust | 4.13 | 38.96 | 39.61 | 203.76 | 18.43 |
| grouped | skew | Before | Conventional C# | 3.84 | 16.23 | 443.37 | 513.47 | 9.47 |
| grouped | skew | Before | Cohesive C# | 3.74 | 16.06 | 448.77 | 528.30 | 9.21 |
| grouped | skew | Before | Lean/Rust | 20.73 | 54.99 | 495.07 | 764.24 | 17.75 |
| grouped | skew | After | Conventional C# | 3.27 | 15.33 | 407.10 | 472.24 | 10.21 |
| grouped | skew | After | Cohesive C# | 3.44 | 13.98 | 385.54 | 441.75 | 9.80 |
| grouped | skew | After | Lean/Rust | 3.78 | 27.84 | 491.21 | 608.78 | 17.10 |

## Lean/Rust single-root moves

Nearest-rank client p95 over 24 moves. The remaining columns show per-move medians
from pg_stat_statements. PostgreSQL time excludes round trips and MongoDB.

| Policy | Shape | Session | Client p95 (ms) | SQL calls | Plan (ms) | Execute (ms) | WAL bytes |
|---|---|---|---:|---:|---:|---:|---:|
| indexed | flat | Before | 38.60 | 11 | 4.273 | 0.987 | 706 |
| indexed | flat | After | 4.29 | 10 | 0.000 | 0.458 | 567 |
| indexed | skew | Before | 20.64 | 11 | 3.903 | 0.854 | 328 |
| indexed | skew | After | 7.56 | 10 | 0.000 | 0.612 | 355 |
| grouped | flat | Before | 25.96 | 11 | 3.056 | 0.903 | 9,368 |
| grouped | flat | After | 7.76 | 10 | 0.000 | 0.500 | 13,807 |
| grouped | skew | Before | 31.96 | 11 | 3.404 | 1.177 | 14,007 |
| grouped | skew | After | 6.27 | 10 | 0.000 | 0.411 | 11,384 |

## Locating affected roots

PostgreSQL medians for just the owner query on each busiest Facility rename
in the resident runs. Calls include the final empty page.

| Policy | Shape | Owners | Calls | Execute (ms) |
|---|---|---:|---:|---:|
| indexed | flat | 200 | 5 | 3.27 |
| indexed | skew | 4,451 | 91 | 22.64 |
| grouped | flat | 200 | 5 | 12.00 |
| grouped | skew | 4,451 | 91 | 57.89 |

## Instrumented worker

Separate flat indexed runs. Median milliseconds per move inside Rust. Phases omit
some work including commit and do not add to the median total.

| Phase | Before | After |
|---|---:|---:|
| MongoDB preparation and catalog | 3.499 | 0.484 |
| PostgreSQL connection or checkout | 2.892 | 0.040 |
| Transaction start, generation and schema checks | 10.047 | 1.504 |
| Root read | 1.212 | 0.263 |
| Related inputs | 4.166 | 0.947 |
| Projection | 0.047 | 0.034 |
| Document and dependency write | 1.675 | 0.361 |
| Per-delivery MongoDB shutdown | 0.650 | Once at exit |
| Whole Rust call | 25.755 | 4.149 |
