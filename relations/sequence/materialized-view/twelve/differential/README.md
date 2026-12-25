# Load Search from source change to committed document

See [interleaved delivery across 2,048 loads](interleaved.md) for bounded
cache results and [ordered single-load delivery](ordered.md) for stable
lookup keys.

This local diagnostic uses the twelve-input Load Search contract and both
references from evals ea2c5550f. It times publication after a committed source
change, including the transaction, application work and full PostgreSQL
document write. The source update and independent readback are outside
timing. MongoDB holds facilities, profiles and preferences.

## What the comparisons mean

* **Conventional** and **adapter** use the existing ISearch implementations.
  Their regular change handlers resolve the owner, maintain their respective
  stores and commit. The adapter runs against SDK a6f749e6.
* **Fresh** and **retained** use the same public differentiated relation,
  sequential bindings, known immutable root and JSONB upsert on a6f749e6.
  Fresh inserts the root into an empty state each time. Retained supplies
  the before and after images to the preceding snapshot and advances only
  after the transaction commits. This pair isolates reuse with a common writer.
* **Flat** runs the retained path against 23c19712. Comparing it with retained
  captures the SDK revision change from indexed arrays through packed blocks.
  Both use the same application code. This comparison includes other changes
  to the projection caches between those revisions.

The diagnostic writer assumes one process, one load, complete ordered events
and no failures. It has no durable checkpoint for cached inputs, replay after
a crash, competing writers or generation switch. Its results estimate potential
savings. They do not establish production performance or semantic parity with
the two durable reference applications. The standard PostgreSQL adapter does
not automatically enable retained snapshots.

## Workload

Each database contains one load, equal numbers of stops and dispatch notes,
one shipment and one tracking event. All stops use one facility. The larger
case uses 96 rows per growing collection to stay within the original limit
of 100. Changes alternate one note's name, one stop's sequence between first
and last, and the carrier's name. Notes are direct children. Stops depend on
a facility lookup and carriers have a profile lookup. These paths can reuse
acquired inputs while still re-evaluating dependent projections.

Each of five turns rotates the five implementations by one position. Size
order alternates. Each combination runs in a fresh .NET process with its own
databases. Each edit kind has 12 warmups followed by 48 samples. There are
7,200 timed commits and 1,800 warmup commits. Every document is checked against
independently constructed data, including array ordering and unrelated fields.
Each process also requires the initial document to fail all three changed
expectations. The fixtures are local and serial. No thread-pool overrides.

## Measurements

Cells show median latency in ms / p95 in ms / mean process allocation in KiB
per edit. Each statistic is the median of five process statistics. Each p95
uses nearest rank over 48 observations and is sensitive to local scheduling.

| Rows per collection | Edit | Conventional | Adapter | Fresh | Flat | Retained |
|---:|---|---:|---:|---:|---:|---:|
| 2 | note | 5.66 / 8.34 / 121.5 | 4.12 / 7.86 / 176.8 | 4.64 / 7.62 / 191.8 | 0.61 / 2.44 / 18.2 | 0.63 / 1.20 / 18.3 |
| 2 | stop | 3.81 / 6.55 / 121.2 | 4.76 / 8.39 / 177.0 | 4.51 / 7.92 / 192.0 | 1.57 / 2.47 / 110.6 | 0.87 / 2.73 / 111.2 |
| 2 | carrier | 4.62 / 6.34 / 125.9 | 4.36 / 6.84 / 176.9 | 4.20 / 9.80 / 191.8 | 0.79 / 1.09 / 107.6 | 0.90 / 2.25 / 108.1 |
| 96 | note | 4.39 / 7.08 / 182.6 | 8.92 / 9.97 / 346.2 | 6.06 / 8.75 / 455.8 | 0.98 / 1.82 / 47.5 | 1.10 / 2.10 / 44.2 |
| 96 | stop | 4.19 / 5.93 / 182.3 | 5.87 / 9.33 / 346.3 | 6.68 / 10.85 / 455.7 | 2.12 / 3.19 / 360.1 | 2.85 / 3.37 / 361.9 |
| 96 | carrier | 4.66 / 7.75 / 186.6 | 6.12 / 10.33 / 346.4 | 5.72 / 9.51 / 455.7 | 2.15 / 3.38 / 334.0 | 3.17 / 3.54 / 334.6 |

## Findings

Retained evaluation beat fresh evaluation on median commit latency in all
30 matched comparisons. Across all 1,440 timed retained edits, no provider
was called. Fresh evaluation made 11 provider calls per edit. Eliminating
those reads accounts for a major difference between the workloads, which
also differ in projection reuse. The instrumented counters cover only the
diagnostic bindings.

For 96 rows, the retained path took 1.10 ms for a note edit, 2.85 ms for
a stop move within the load and 3.17 ms for a carrier rename. The corresponding
conventional times were 4.39, 4.19 and 4.66 ms. The retained stop and carrier
paths still allocated about twice as much as conventional C#. The existing
Cohesive adapter also trailed conventional C# in all three high-fanout cases.

Chunking alone did not consistently improve latency. At 96 rows retained
won 3/5 note comparisons and only 1/5 each for stop and carrier against
flat. Note allocations dropped from 47.5 to 44.2 KiB per edit. The stop and
carrier paths fall back to broader evaluation on both revisions. Even the
two-row cases, where no blocks are packed, showed substantial timing
variation. These runs on a shared host do not support attributing the
latency gap between revisions to the storage representation.

## Phase probe

Six extra paired runs alternate flat and retained at 96 rows. The SDK core
and relations binaries matched the corresponding primary-run binaries byte
for byte. The additional 1,728 timed commits passed the same checks. The
table gives the median across processes of each phase's median microseconds.
These independent medians need not sum to the primary timings. Evaluation
includes applying the change and checking the affected root. Write includes
the JSONB upsert and commit. Transaction setup and disposal are outside
these three probes.

| Edit | SDK | Evaluation µs | JSON µs | Write and commit µs |
|---|---|---:|---:|---:|
| note | flat | 61.4 | 64.8 | 746.3 |
| note | retained | 71.7 | 66.2 | 781.0 |
| stop | flat | 1073.4 | 67.8 | 758.1 |
| stop | retained | 1263.5 | 72.7 | 1026.5 |
| carrier | flat | 1056.2 | 67.2 | 796.4 |
| carrier | retained | 1284.7 | 70.7 | 875.6 |

A note edit reuses 97 direct child projections, while the stop and carrier
changes reuse 98. The counter excludes all 96 stops because the stop
projection also reads a facility. Likewise a carrier has a downstream
profile. The dependency graph prevents the current single-item or terminal
parent patch from applying. Even with zero additional provider calls,
evaluation exceeds 1 ms for these changes. JSON serialization costs about
70 µs. For a direct note, the write and commit dominate.

The next useful SDK experiment would retain downstream lookup identities
when only an unrelated field changes. A sequence change keeps the facility
ID and a carrier rename keeps the profile key. Exercise key changes, moves
and missing lookups as controls. Durable cache recovery and cutover still
need explicit design before enabling this path in the PostgreSQL adapter.

## Reproduction

Use Python 3.13, .NET 10, Docker, the repository PostgreSQL and MongoDB
images and clean SDK worktrees at the indicated revisions. Run from this
directory with unused output paths. The primary archive was collected at
evals 8860a5b7 before optional timing probes were added. The default build
leaves phase instrumentation disabled. Results retain input hashes, image
identities and raw per-edit samples. No historical package pin is changed.

```sh
python3.13 measure.py /tmp/load-primary /path/to/a6f749e6 /path/to/23c19712
python3.13 measure.py /tmp/load-phases /path/to/a6f749e6 /path/to/23c19712 --phases
python3.13 summarize.py measurements.json
python3.13 summarize.py phases.json
```
