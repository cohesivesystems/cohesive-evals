# Benchmarking twelve-input Load Search

[Results](Results.md) · [Indexed samples](performance.json) · [Original schema](stock.json) · [Correctness](README.md)

[Follow-up run](dependencies/README.md) compares all three implementations
after the Rust build path switched to direct dependency inserts. The
observations below describe the original baseline.

[Dependency strategy results](strategies/README.md) compare the ordered
layout with grouped membership and indexed source lookups.

[Provider batching results](acquisition/README.md) rerun the indexed
and grouped profiles with bounded overlap and show PostgreSQL calls and rows.

[Incremental execution](incremental/README.md) compares per-operation and resident
provider lifetimes and profiles single-root moves.

[High-fanout refresh](fanout/README.md) measures grouped owner discovery,
page writes and renames affecting up to 4,451 owners.

## What to investigate first

1. **Index compatibility.** The unmodified schema missed the first-build
   deadline with Rust. In the extended run, PostgreSQL spent 448.83 of
   496.92 seconds executing the three affected child queries. Those queries
   took 0.58 seconds combined in the first flat indexed run.
   All 18 probe plans used sequential scans before setup
   and index scans afterwards. The [storage advisor follow-up](https://github.com/cohesivesystems/cohesive/issues/1153)
   should surface the comparison required by the emitted SQL and verify the
   deployed index collation.
2. **Dependency reconciliation.** In the indexed run the median PostgreSQL
   execution time of Rust's dependency statement was 35.82 s flat and 31.20 s
   skewed. Median generation retirement cost less than one second in both
   distributions. The [persistence follow-up](https://github.com/cohesivesystems/cohesive/issues/1155)
   should first test whether a new generation page can skip checking for
   obsolete dependencies. A refresh of already-published roots still needs
   to remove old owners. The observed time includes necessary writes too.
3. **Small changes.** A single Stop move took a median 20–27 ms in Lean/Rust
   versus 3–6 ms in the C# arms. Isolate connection setup and acquisition
   round trips before attributing that difference to projection.

## Design

Compare three implementations of the same [twelve-input contract](../task.md).
Rebuild the [current C# comparison](../current_scale.py) and use the same
[100K fixture](../Scale.cs), [change schedule](../ScaleCycles.cs), .NET clock,
write monitor and independent expected-document verifier for all three arms.
All measurements in these tables come from new runs.

* **Conventional C#** uses the existing [overlap control](../current_scale.py).
  It overlaps MongoDB reads with sequential SQL child reads, joins several
  sources in SQL and looks up affected owners from source indexes.
* **Cohesive C#** uses the [current reference](../references/current/Cohesive.cs)
  with the [pinned SDK](https://github.com/cohesivesystems/cohesive/commit/0e36a285babc18c475095422125cfccd0816e829),
  concurrent reads, provider batching and indexed source lookups.
* **Lean/Rust** uses [Search.lean](Search.lean) and the
  [pinned SDK](https://github.com/cohesivesystems/cohesive/commit/bbd8e5a0b9ffa80195656521c73a8047f0f1f28c).
  A [resident worker](resident.rs) admits the artifact once and calls
  `BackfillPlan.rebuild` and `apply_change` on the release build. Rust reads
  sources sequentially and persists a reverse dependency for each distinct
  lookup, key and load. On this fixture that is eight entries per load.

The [C#](csharp.py) and [Rust](gate.py) preflights use disposable databases.
All three must match the eleven reference checks and both dropped-change
controls. Rust also repeats the nine supplemental deliveries. The Rust gate
runs the release CLI. The timed worker links the same SDK and uses the
same artifact. The scale verifier checks its actual writes independently.

### Timing boundaries

Each process stays up for one distribution. Each has an independent
PostgreSQL database and MongoDB database on shared local Docker servers.
Only one worker runs an operation at a time. The fixture supplies a fixed
seed, 100,000 loads, two rows per child collection per load, pages of 50
loads and at most 100 results per related input per page. The flat and
skewed fixtures differ in key popularity.

The .NET stopwatch covers the awaited rebuild or change, including publication
and retirement of the previous generation when applicable. For Rust this
includes the [bridge](Resident.cs), a local pipe round trip, JSON change
encoding and decoding, and opening and closing database clients for the call.
C# holds its primary PostgreSQL connection and MongoDB client open. All
implementations exclude process start, model compilation, initialization,
source mutation, statistics reset, counter collection and verification.
The .NET allocation counter would miss the Rust heap, so allocation figures
are omitted.

After **every** measured operation the fixture compares the sorted write set
with expected IDs and checks every affected document, including all arrays.
A first publication and four replacements are followed by twelve mixed
cycles. Each cycle moves a Stop, renames the vacated and joined Facilities,
moves the Stop back, then renames the restored, middle and busiest Facilities.
A cycle duration is the sum of the seven measured calls. The smaller-rename
column pools the four renames other than the busiest one. The busiest rename touches
200 flat or 4,451 skewed loads. The [runner](measure.py) rotates all six
arm orders twice during the twelve cycles. Four replacements per distribution
are too few to balance all orders or estimate tail latency.

### Why two schemas

The first flat Rust attempt on the [original schema](../scorer/Schema.cs)
exceeded the existing 120-second worker response deadline. The clock for
that deadline includes verification. No timing was inferred from the timeout.
[stock.py](stock.py) reruns one original-schema flat publication per arm
on fresh databases with the same binaries and a 1,200-second deadline.

The original owner indexes on shipments, tracking events and dispatch notes
inherit `en_US.utf8`. Rust emits `COLLATE "C"` for exact text semantics. On
these databases the ordinal 50-key query uses a sequential scan under the
original layout. The extended run retains every original index and gives
**every arm** seven additional B-trees with C collation before timing.

| Tables | Indexed column |
|---|---|
| shipments, tracking_events, dispatch_notes | load_id |
| carriers, customers, equipment, equipment_types | id |

The Load and Stop keys already have C collation. The runner records
`EXPLAIN` before and after setup for each of the three large child sources.
These are representative 50-key queries. The statement counters measure
the workload itself. Index build time and maintenance on source writes are
outside the comparison.

### Interpretation

The workload serializes deliveries outside stable rebuilds. Both C# arms
can consult indexed current owners under delivery assumptions. Rust retains
the owners used for the published generation. The implementations also
differ in acquisition order, connection lifetimes and publication protocols.
Treat this as application-level evidence. A language speed comparison or
an estimate of the gain from any single change would need separate controls.

PostgreSQL counters use the existing [top-level statement reader](../RebuildCosts.cs).
Each sample's `sql` rows follow `columns`, and the first value indexes
`statements` in [performance.json](performance.json). Durations include
server work such as triggers and cascading deletes. A single network round trip can carry several statements. WAL measures
PostgreSQL write-ahead log volume. Concurrent server times can overlap. Subtracting their sum from client
time cannot isolate application CPU.

## Reproduce

Run from the cohesive-evals root. Use Python 3.13, .NET 10, Docker, Rust 1.98.1 and the
pinned Lean toolchain and a local Cohesive repository containing
both commits above. Use fresh output directories outside the repository.
Allow time for two full distributions and the original-schema replay.

```sh
export PYTHONPATH=.
wide=relations/sequence/materialized-view/twelve/lean-rust
sdk=/path/to/cohesive
out=$(mktemp -d)
python3.13 -B "$wide/build.py" "$sdk" "$out/sdk"
python3.13 -B "$wide/release.py" "$out/sdk" "$out/release"
python3.13 -B "$wide/gate.py" "$out/sdk" "$out/release" "$out/checked"
python3.13 -B "$wide/csharp.py" "$sdk" "$out/csharp"
python3.13 -B "$wide/measure.py" "$out/csharp" "$out/release" "$out/checked" "$out/indexed"
python3.13 -B "$wide/stock.py" "$out/indexed" "$out/stock"
```

The two outputs are `$out/indexed/report.json` and `$out/stock/report.json`.
To audit the checked-in records without running the databases, use
`python3.13 -B "$wide/test_performance.py"`. To regenerate the tables after
copying a new pair of reports, run `python3.13 -B "$wide/summary.py" --write`.
