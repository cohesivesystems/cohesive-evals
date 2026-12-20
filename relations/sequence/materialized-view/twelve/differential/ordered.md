# Ordered publication with stable lookup keys

In the twelve-input Load Search task a stop has a facility and a carrier has
a profile. Reordering a stop preserves its facility ID. Renaming a carrier
preserves its profile key. The candidate reuses downstream projections in
both cases. The note edit remains a direct-child control.

## Result

The ordered PostgreSQL adapter won all 30 matched median comparisons against
each of the two other durable implementations. At 96 stops it cut median
publication latency by 50% for reorders and 62% for carrier renames compared
with conventional C#. The ordered path allocated 57.7 and 47.4 KiB respectively
versus 182.3 and 186.6 KiB. All 7,200 timed commits and 1,800 warmups passed
independent full-document reads. Each of the 50 processes also checked three
stale-document controls.

These measurements favor the cache. They represent sustained edits to one
load after priming. The ordered worker retains one single-root page. No claim
is made for sparse updates, high fanout across roots, new lookup keys, cold
starts, competing writers or crash recovery throughput. The worker requires
a complete stream of committed change images in order across all inputs.
The existing refresh path remains appropriate for invalidations. The
worker writes a full document even on a cache hit.

## Comparison

* **Conventional** and **adapter** use the [conventional](../references/Conventional.cs)
  and [Cohesive](../references/Cohesive.cs) references with ordinary delivery.
* **Ordered** uses the same adapter and setup and changes the publication
  call to `view.ApplyOrderedAsync(before, after)`. The staged reference exposes
  its underlying view to the driver. Each delivery must report one affected
  root. The driver checks the stored application document outside the timer.
* **Previous** and **retained** run the [same diagnostic writer](README.md)
  on SDK a6f749e6 and 391c8d20, respectively. This pair isolates projection
  reuse from the durable adapter. Their known-root upsert bypasses the gate,
  generation checks and reverse lookup. They do not offer the same guarantees.
  The durable implementations all run in the candidate harness.

See [raw measurements](ordered.json) for per-edit timings, input hashes,
SDK revisions and fixture IDs. [Measurement protocol](README.md#workload)
is unchanged. Five turns rotate arm order, with a fresh database and process
for each arm and size. Timings start after the source update and include
commit. Cells show p50 ms / p95 ms / mean allocated KiB, taking the median
of each statistic over five processes. Compare within this run because local
database scheduling varied considerably between runs.

| Rows per collection | Edit | Conventional | Adapter | Ordered | Previous | Retained |
|---:|---|---:|---:|---:|---:|---:|
| 2 | note | 5.94 / 9.88 / 121.5 | 6.40 / 12.17 / 177.1 | 3.14 / 4.43 / 26.9 | 1.12 / 1.68 / 18.3 | 1.42 / 4.38 / 18.6 |
| 2 | stop | 7.06 / 11.58 / 121.3 | 7.95 / 13.01 / 177.2 | 2.91 / 3.83 / 27.0 | 1.61 / 2.91 / 111.3 | 1.21 / 1.86 / 18.4 |
| 2 | carrier | 7.08 / 11.29 / 125.9 | 7.58 / 13.77 / 177.2 | 2.94 / 4.46 / 25.4 | 1.74 / 2.18 / 108.2 | 1.40 / 2.65 / 16.7 |
| 96 | note | 7.15 / 10.47 / 182.4 | 8.89 / 15.07 / 346.6 | 3.18 / 6.23 / 56.6 | 1.58 / 2.14 / 44.4 | 1.60 / 3.93 / 44.8 |
| 96 | stop | 6.37 / 9.58 / 182.3 | 8.28 / 12.14 / 346.5 | 3.16 / 6.55 / 57.7 | 2.75 / 3.57 / 361.9 | 1.58 / 2.23 / 46.5 |
| 96 | carrier | 8.18 / 11.29 / 186.6 | 7.65 / 10.84 / 339.3 | 3.11 / 4.31 / 47.4 | 2.49 / 3.51 / 334.6 | 1.44 / 2.05 / 39.1 |

The retained diagnostic reused 193 of 194 child projections on a stop edit,
up from 98. It reused all 194 on a carrier rename, up from 98. The former
diagnostic also made zero provider calls on these warmed edits, so the
allocation reduction from 361.9 to 46.5 KiB on reorders and 334.6 to 39.1 KiB
on renames occurs after acquisition. Both edits were faster in all five
large-case pairs. The note control was faster in only two of five and showed
little change in allocated bytes. Reuse counters refer only to the diagnostic
writers. The adapter is assessed by committed outcomes and total costs.

## Reproduction

Use clean local SDK checkouts at 391c8d20 and a6f749e6, Python 3.13, .NET 10,
Docker and the same fixture images as the original diagnostic. Run from this
directory with a fresh output directory.

```sh
python3.13 measure.py /tmp/load-ordered /path/to/391c8d20 /path/to/a6f749e6 --ordered
python3.13 summarize.py /tmp/load-ordered/report.json
python3.13 summarize.py ordered.json
```
