# Ordered change delivery across 2,048 loads

All 49,152 timed publications, 96 warmups and 16,384 final document checks
passed on SDK `ca0ef032`. The 2,048-root worker patched every revisit. It
used 76.8 KiB per publication on average versus 118.1 KiB for conventional
C#, while growing the managed heap by about 52 MiB. The 256-root worker
patched only nearby revisits. It used about 6 MiB of additional live memory
and allocated more per publication than conventional C# across this schedule.

## Publication costs

Cells show pooled median ms / p95 ms / mean allocated KiB across two rounds.
Each phase includes 4,096 observations per worker configuration.

| Pass | Conventional C# | Cohesive refresh | Ordered 256 | Ordered 2,048 |
|---|---:|---:|---:|---:|
| First | 7.51 / 13.06 / 118.2 | 7.10 / 11.53 / 169.7 | 5.51 / 8.74 / 179.9 | 4.39 / 7.90 / 180.1 |
| Near | 7.35 / 13.55 / 118.1 | 7.12 / 13.76 / 169.6 | 2.25 / 7.86 / 25.5 | 1.77 / 3.13 / 25.5 |
| Wide | 7.37 / 13.71 / 118.0 | 6.20 / 11.50 / 169.6 | 6.06 / 11.53 / 179.6 | 1.48 / 7.07 / 24.6 |
| All | 7.40 / 13.40 / 118.1 | 6.86 / 12.08 / 169.7 | 4.71 / 9.24 / 128.4 | 2.04 / 7.13 / 76.8 |

In each round the smaller cache made 2,048 patches, reacquired 4,096 roots
and evicted 3,840 pages. The larger made 4,096 patches, reacquired 2,048
roots and evicted none. Reuse reduced allocations to 25 KiB per edit.
A miss allocated about 180 KiB, roughly 10 KiB above ordinary refresh.
The wider sweep shows why the distance between updates matters when
choosing capacity.

## Variation between runs

Median milliseconds in execution order follow. First touches never reused a
page, yet their timings varied substantially across workers. The larger
cache also ran in the middle of both rounds. Host load and order can affect
the comparison. Treat the timings as observations on this machine. The
cache decisions and allocation changes are stronger evidence of reuse.

| Round | Worker | First | Near | Wide |
|---|---|---:|---:|---:|
| 1 | conventional | 6.67 | 6.85 | 6.98 |
| 1 | refresh | 5.99 | 5.62 | 4.26 |
| 1 | 256 | 5.28 | 2.03 | 4.47 |
| 1 | 2048 | 4.98 | 2.04 | 1.53 |
| 2 | 2048 | 3.85 | 1.53 | 1.44 |
| 2 | 256 | 5.80 | 2.52 | 7.24 |
| 2 | refresh | 7.68 | 7.83 | 7.50 |
| 2 | conventional | 8.25 | 7.84 | 7.74 |

Total time sums only measured publication calls. The heap column includes
all managed objects still reachable in the process.

| Worker | Total seconds, rounds 1 / 2 | Mean heap growth MiB |
|---|---:|---:|
| conventional | 62.38 / 63.55 | 0.28 |
| refresh | 39.98 / 64.75 | 0.14 |
| 256 | 28.82 / 40.01 | 5.59 |
| 2048 | 20.19 / 17.91 | 52.23 |

## Method

The [driver](Interleaved.cs) uses the same twelve-input applications as
[the single-load run](ordered.md). Conventional C# is unchanged. The staged
Cohesive constructor takes an additional delivery contract passed to
`.ChangesFrom(changes)`. All four workers call `ISearch.ApplyAsync`. Default
refresh treats changes as invalidations. The other two workers declare complete
ordered delivery across all inputs with limits of 256 and 2,048 roots.

Each worker gets a fresh process and isolated PostgreSQL and MongoDB databases.
Each of 2,048 loads has its own carrier and profile, two stops, two dispatch
notes, one shipment and one tracking event. Facility, preferences, customer and
equipment keys are shared. After backfill and 12 reversible warmup updates, the
driver opens a new worker with an empty cache on the warm connection. A fixed
permutation (seed 166) determines the order.

1. Visit 128 loads once each (**first**).
2. Visit those same 128 in the same order (**near**, 127 intervening roots).
   Repeat these two passes on disjoint groups until all 2,048 have been visited.
3. Visit all loads again in the original order (**wide**, 2,047 distinct
   intervening roots).

Each load gets a note edit, a stop reorder and a carrier rename in rotating
order. Every edit targets a single root and keeps its lookup keys. The driver
commits each source mutation before starting the timer. Timings include
reverse lookup, document publication and commit. A full independent document
check follows every edit outside the timer. A final sweep checks every load
again. The [controller](interleaved.py) compares the root order across runs
and simulates LRU independently to check every patch decision and the final
worker counters.

The second round reverses worker order. The default .NET thread pool is
unchanged. Allocations are process-wide deltas during publication. Heap growth
is the change in live managed bytes after forced collections before and after
the measured run, averaged across both processes per configuration. It includes
other runtime and application state. The limit counts roots, so larger documents
can retain more bytes at the same capacity.

This is a serial workload with controlled reuse distances. It does not measure
concurrent writers, changes to lookup keys, invalidations affecting multiple
roots or replay of an out-of-order stream.

## Reproduce

Use SDK `ca0ef032`, .NET 10, Python 3.13 and Docker. From the twelve-input
directory, supply a fresh output directory and the SDK checkout.

```sh
python3.13 differential/interleaved.py /tmp/load-interleaved /path/to/cohesive
python3.13 differential/summarize.py /tmp/load-interleaved/report.json
python3.13 differential/summarize.py differential/interleaved.json
```

Use `--smoke` on the first command for a 32-load correctness check. The
summarizer requires the full run. The [archived report](interleaved.json)
contains the original observations, input hashes and fixture identities.
