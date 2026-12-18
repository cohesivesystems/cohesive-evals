# Twelve-input Load Search with Lean and Rust

The [100K comparison](Results.md) measures this application alongside both C# references.
See the [method](Benchmark.md) for index requirements and timing boundaries.

[Search.lean](Search.lean) declares the complete [stage seven task](../task.md).
The same Rust host handles rebuild, publication, refresh and cold reads.
The [SDK revision](https://github.com/cohesivesystems/cohesive/commit/bbd8e5a0b9ffa80195656521c73a8047f0f1f28c)
is pinned in [build.py](build.py).

## What changes from stage six

The Load drives four independent collections in PostgreSQL. Stops retain
sequence order with ID as the tie-breaker. Shipments, tracking events
and dispatch notes use ordinal ID order. Missing children yield empty arrays.

A scalar lookup may continue from a matched intermediate, for example

```lean
EquipmentType := lookup optional e in equipment key e.id via l.equipmentId select
  lookup optional t in equipmentTypes key t.id via e.typeId select t.name
```

The same rule resolves MongoDB Profiles and Preferences from matched
PostgreSQL Carriers and Customers. Each path shares its first read with
the corresponding name field. A missing Carrier yields null for both
fields even if a Profile exists. Stops look up Facilities in MongoDB.

## What the evidence covers

The [report](report.json) reproduces the [C# verdicts](../qualified.json)
for the same eleven checks. The two dropped deliveries fail at `chain`
and `move`. Each case uses a fresh database, the same artifact and the
same host binaries. This is a correctness run. It supplies no performance
or model-cost comparison.

[run.py](run.py) stages private copies of the [scorer](../scorer/Program.cs)
and [six-stage bridge](../../lean-rust/Bridge.cs). It adapts the constructor,
translates fixture image types, binds physical observation tables and extends
the PostgreSQL log and MongoDB profiler observers. The bridge starts a new
process for each operation. It supplies no projected documents, affected keys
or checkpoints. The report records observed source batches, committed page
boundaries, and restart and failure observations. The inherited `facilities`
counter counts finds across all three collections. `sources` retains the
individual collection names and key sets.

A fourth, [supplemental schedule](Supplement.cs.inc) exercises nine more
deliveries. It covers Carrier, Customer, Equipment, Stop, TrackingEvent and
DispatchNote changes in addition to the six types delivered by the original
scorer. It checks detached Profile and Equipment Type keys refresh zero roots.
These checks are separate from the eleven benchmark verdicts.

The fixture delivers changes sequentially outside rebuilds. Sources must
remain stable during a rebuild and its retries. PostgreSQL publishes each
generation and commits each refresh atomically. MongoDB reads are independent.
Rust retains per-root reverse dependencies and reads sources sequentially.
This qualification does not exercise the C# source-index or concurrent-read
optimizations.

## Reproduce

From the repository root, use an SDK checkout containing the pinned commit,
Python 3.13, the pinned Lean and Rust toolchains, .NET 10 and Docker.
Choose new build and output directories outside both repositories.

```sh
export PYTHONPATH=.
wide=relations/sequence/materialized-view/twelve/lean-rust
python3.13 -B "$wide/build.py" /path/to/cohesive /tmp/wide-sdk
python3.13 -B "$wide/run.py" /tmp/wide-sdk /tmp/wide-run
python3.13 -B "$wide/test_evidence.py"
```

The last command audits the checked-in record offline. Fresh builds may
differ in binary hashes and database generation identifiers. Compare the
verdicts and observed key batches before replacing the evidence.
