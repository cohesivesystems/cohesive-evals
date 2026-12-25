# Repeated-tenant p99 with balanced call and loading order

**The earlier +2.08% whole-page p99 change did not reproduce.** Across 12 processes, [SDK f3c13a03](https://github.com/cohesivesystems/cohesive/commit/f3c13a03b2fefdddcb63b5e96725f5cb472cfe5b) was 0.23% below the average p99 of two identical copies of [merged SDK 8749e2cb](https://github.com/cohesivesystems/cohesive/commit/8749e2cbbea7e1e46ce9f70318dc048f316ed691) and won 224 of 432 balanced blocks. It was 0.51% slower than the first control and 0.73% faster than the second. The two controls differed by 0.48%. The best-supported conclusion is roughly unchanged whole-page p99. Candidate p99 remained 2.80% above hand-written C#.

[Earlier comparisons](../README.md) used separate processes for the original and reversed call orders. Repeated-tenant p99 rose in all six original trials. Across those trials the p99 for empty pages, which skip the changed decoder, rose 4.08%. Swapping slots reduced the overall increase to 0.84%. The current check holds the runtime and pool fixed while varying order, includes an identical-binary control, and reports the original batch size as well as larger balanced blocks.

## Balanced blocks

The [client](profile.patch) loads the merged adapter twice from the same file in two separate assembly load contexts. Each has its own prepared reader and workspace. A third context loads the candidate. The fourth reader uses hand-written Npgsql. All share one connector with standard resets and auto-prepare. The [first pass](balanced/summary.json) and [reverse pass](reverse/summary.json) use unmodified SDKs. Both passes use the exact same client and adapter binaries. [Joint replay](joint.json) verifies hashes across both passes and rejects duplicate captures.

Within each six-process pass, each fresh process loads the three SDK readers in a different order. In every block it runs all six circular arrangements of the four callers. Each arrangement rotates the starting caller at each cursor, giving all 24 linear orders equally often. The starting arrangement changes by block and process. Payload verification after each call checks the order, ID, tenant and number. The four cursors return 8, 3, 0 and 8 rows. One serial caller runs in Linux in Docker on macOS, using PostgreSQL 17.10, Npgsql 10.0.3 and .NET 10.0.13.

- Two passes × six processes × 36 measured blocks × six arrangements × 512 calls × four readers = 5,308,416 checked timed calls. Two warmup blocks per process are excluded.
- Each block contains 3,072 calls per arm. For each arm, compute the median and nearest-rank p99 within the block. For each percentile, divide the candidate by the arithmetic mean of the two control percentiles from that block. The tables use medians of paired ratios. A negative value means less time. Each control percentile uses the same number of calls as the candidate.
- The two controls are labelled A (`pooled`) and B (`clone`). D is the candidate (`direct`). C# runs in the default context. The combined result gives each block equal weight. Blocks within one process are correlated. Process medians describe repeatability.

| Process and SDK loading order | p50 vs controls | p99 vs controls | p99 vs A | p99 vs B | B vs A p99 | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First · A → B → D | +0.20% | +0.11% | -0.68% | +0.43% | -1.52% | +1.45% |
| Second · A → D → B | +0.27% | +1.01% | +0.21% | +0.99% | +0.36% | +1.54% |
| Third · B → A → D | -0.08% | +0.85% | +1.06% | +1.81% | +0.80% | +2.96% |
| Fourth · B → D → A | -0.12% | +0.77% | +2.22% | +0.10% | +0.57% | +2.49% |
| Fifth · D → A → B | -0.22% | -1.62% | -1.40% | -1.81% | +0.24% | +5.07% |
| Sixth · D → B → A | +0.06% | -0.74% | -0.17% | -0.64% | +1.64% | +4.26% |
| Forward pass | +0.02% | -0.08% | +0.33% | -0.09% | +0.40% | +2.62% |
| Reverse first · D → B → A | -0.17% | -0.38% | +0.54% | -1.27% | +0.42% | +1.82% |
| Reverse second · D → A → B | -0.22% | -0.02% | +1.17% | -0.84% | +0.47% | +2.74% |
| Reverse third · B → D → A | +0.01% | -0.38% | -0.47% | -0.36% | -0.82% | +4.27% |
| Reverse fourth · B → A → D | +0.09% | -0.85% | -0.75% | -1.07% | -0.95% | +3.41% |
| Reverse fifth · A → D → B | -0.12% | -1.88% | +0.99% | -3.27% | +3.63% | +3.08% |
| Reverse sixth · A → B → D | -0.11% | +0.09% | +1.90% | -0.68% | +2.58% | +3.07% |
| Reverse pass | -0.11% | -0.38% | +0.69% | -1.13% | +0.51% | +2.98% |
| Joint | -0.03% | -0.23% | +0.51% | -0.73% | +0.48% | +2.80% |

| Result size | p50 vs controls | p99 vs controls | p99 vs A | p99 vs B | B vs A p99 | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | -0.03% | -1.10% | -0.59% | -0.24% | +0.19% | +1.38% |
| 3 | -0.07% | -0.73% | +0.35% | -0.90% | +0.32% | +3.50% |
| 8 | -0.03% | -0.39% | +0.56% | -0.41% | +0.12% | +3.33% |

### Loading order and elapsed time

The first pass showed a lower candidate p99 only when the candidate loaded first, in the last two processes. We then repeated the six loading sequences in reverse chronological order. Each sequence appears once in each pass at complementary positions. The table groups blocks by the candidate's assembly loading position, independently of the order of timed calls.

| Candidate load position | p50 vs controls | p99 vs controls | p99 vs A | p99 vs B | B vs A p99 | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| first | -0.13% | -0.52% | +0.64% | -1.09% | +0.60% | +2.89% |
| second | -0.02% | -0.21% | +0.35% | -0.48% | +0.83% | +2.75% |
| third | +0.02% | +0.08% | +0.51% | -0.56% | -0.29% | +2.75% |

The candidate was 0.08% below the control average on the first pass and 0.38% below it on confirmation. Its paired difference for each loading position stayed between −0.52% and +0.08%. In both passes the candidate was slightly slower than A and slightly faster than B. The sign depends on which identical control serves as the reference. The experiment does not show a consistent decoder penalty.

### Original-size comparison

At 512 calls per arm, the sixth slowest call determines the p99. At 3,072 calls it is the 31st slowest. To separate batch size from call order, the table below recomputes the earlier 512-call statistic in each arrangement. C# completes each cycle. The start rotates. The last three rows give each pass separately and the two passes combined. Each pass has 216 paired batches per cycle, or 1,296 in all. The per-cycle rows below refer to the first pass.

| SDK call cycle | p50 vs controls | p99 vs controls | p99 vs A | p99 vs B | B vs A p99 | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A → B → D | -0.02% | -1.52% | -0.33% | +0.72% | -1.06% | +1.35% |
| A → D → B | -0.17% | -0.52% | +0.76% | -0.19% | -0.23% | +2.97% |
| B → A → D | -0.12% | -0.99% | -0.66% | -0.08% | +0.56% | +3.97% |
| B → D → A | -0.15% | -0.91% | +0.55% | -0.10% | -0.11% | +4.49% |
| D → A → B | +0.32% | -1.15% | -0.07% | -1.05% | +1.06% | +2.60% |
| D → B → A | +0.48% | -1.05% | -0.27% | -0.25% | +1.56% | +3.09% |
| Forward pass | +0.03% | -0.99% | 0.00% | -0.02% | +0.27% | +3.20% |
| Reverse pass | -0.12% | -0.41% | +0.49% | -0.24% | +0.27% | +3.43% |
| Joint | -0.02% | -0.75% | +0.25% | -0.13% | +0.27% | +3.28% |

With the earlier grouping of 36 rounds per process and call order, the p99 change between **identical** control DLLs ranged from -4.68% to +4.93%. Its magnitude reached at least 2.08% in 28 of 72 process/order combinations. These combinations share processes, so they provide a noise check. They cannot establish the probability of a change across six independent trials.

This experiment replaces the historical third SDK with a second merged reader and changes scheduling and warmup. It cannot assign the old result to a single cause. The controls show how much ordering and run conditions matter when interpreting small p99 differences. They do not prove exact equivalence.

## Where slow calls spent time

A separate [instrumented comparison](phases/summary.json) reused the [execution](../../page-cost/sdk.patch) and [row loop](../../page-finish/sdk.patch) clocks on both SDK builds. The [client](phases.patch) retrieves the four intervals after the timed await. Replay checks that they sum to the wall duration for every SDK call. Each process ran 12 measured blocks after two warmups, giving 884,736 checked calls. Use the uninstrumented study above for end-to-end claims. These trials did not reverse the loading sequence.

The following table selects each SDK arm's calls at or above its own whole-page p99 in each block, including ties. All columns refer to the same selected calls within a row. Values are arithmetic means in microseconds. Setup ends at the call to `ExecuteReaderAsync`. Execution ends when that await returns and includes database, network and continuation time. Rows include advancing through the final row. Finish covers reader disposal, command release, projection and return.

| Reader | Tail calls | Setup | Execute | Rows | Finish | Execution share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 2,234 | 6.47 | 1042.55 | 7.81 | 16.24 | 97.16% |
| B | 2,232 | 6.97 | 1097.91 | 7.65 | 13.19 | 97.53% |
| Candidate | 2,232 | 6.31 | 1049.11 | 7.23 | 13.01 | 97.53% |

Independent stage percentiles below describe the whole sample. They cannot be added to reconstruct p99. Time outside execution is computed per call before taking its percentile.

| Phase | Candidate p50 vs controls | Candidate p99 vs controls | A p99 µs | B p99 µs | Candidate p99 µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Setup | +1.59% | +2.95% | 7.833 | 7.896 | 7.854 |
| Execution | -0.05% | -0.63% | 302.188 | 299.166 | 299.708 |
| Reading rows | +0.05% | -1.30% | 9.271 | 9.500 | 9.416 |
| Finish | +0.00% | -2.46% | 16.291 | 16.958 | 16.458 |
| All time outside execution | +0.96% | -0.99% | 29.145 | 29.062 | 29.749 |

Execution accounted for 97.53% of the candidate’s mean wall time on these tail calls, similar to both controls. Paired row-reading p99 fell 1.30%, and p99 outside execution fell 0.99%. The measurements do not implicate the changed decoder in a repeatable whole-page slowdown. They cannot distinguish PostgreSQL execution from socket delivery or scheduling inside the provider await, or explain the 2.80% gap to C# on their own. The measured benefit in the original study remains local to the row loop.

## Reproduction

Replay offline from the eval checkout using Python 3.13.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k tail_rotation
```

For fresh trials, use a Cohesive checkout containing both commits in `sdk`, plus Docker and .NET 10. The verified matrix selects the candidate. Run the studies sequentially. The third command reuses the first build.

```sh
work=$(mktemp -d)
for study in tail-rotation tail-phases; do
    python3.13 -B "$probe/profile_allocations.py" "$sdk" --study "$study" \
        --baseline "$probe/page-tail/native" --work "$work/$study"
done
python3.13 -B "$probe/profile_allocations.py" "$work/tail-rotation" --study tail-reverse \
    --baseline "$probe/page-tail/native" --work "$work/tail-reverse"
```
