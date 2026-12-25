# Incremental Load Search with resident providers

[Client timings and worker profiles](Results.md) · [Runtime PR](https://github.com/cohesivesystems/cohesive/pull/1164) · [Benchmark issue](https://github.com/cohesivesystems/cohesive-evals/issues/473)

**Median single-root moves fell 75–84%**, from 17.60–23.92 ms
to 3.78–4.65 ms. In these runs the new worker came within 0.23–0.71 ms
of Cohesive C# across both layouts and distributions. PostgreSQL reported
zero median planning time for single moves on the resident worker.
The worker still validates the root key, pinned source indexes and
MongoDB collections on every delivery.

The improvement varies with the number of owners. Indexed mixed cycles
fell from 355 to 133 ms flat and 566 to 538 ms skewed. The busiest
indexed skewed rename increased from 404 to 439 ms. Grouped changes
still spend more time finding owners. The 4,451-owner rename took
91 owner queries for either policy. Median server execution across
those queries was 57.89 ms grouped and 22.64 ms indexed.

The before and after runs were separate sessions. Control timings also
moved, including flat indexed Cohesive C# moves from 5.12 to 3.20 ms.
Connection reuse, prepared statement reuse, the combined transaction
start and catalog batching shipped together. The numbers describe their
combined effect in this fixture. They cannot isolate each contribution
or establish a consistent rebuild improvement.

In the separate flat indexed profile the median Rust call fell from
25.76 to 4.15 ms. Transaction start and validation accounted for the
largest measured reduction, from 10.05 to 1.50 ms. MongoDB preparation
and catalog checks fell from 3.50 to 0.48 ms. PostgreSQL setup fell from
2.89 ms to a local checkout. Very short phases include probe overhead.

## What changed

The [previous worker](../resident.rs) held the admitted plan for the life
of the fixture. Each change opened PostgreSQL, constructed the MongoDB
client, checked each collection, refreshed all affected roots, and shut
down MongoDB. Both C# implementations already reused a bound connection
and MongoDB client.

The [resident worker](resident.rs) binds one SDK session before signaling
readiness, after the same store initialization. PostgreSQL opens lazily.
The first publication pays for establishing connections. Session shutdown
follows the last operation, outside the client clock. Each change still
checks every required MongoDB collection, now together per domain, and
starts one PostgreSQL read-committed transaction. Root and route checks
run after acquiring the publication lock. No source rows, index decisions
or generation identities are reused across changes. A worker consumes an
idle connection between deliveries.

## Protocol

Compare [41001b4f](https://github.com/cohesivesystems/cohesive/commit/41001b4f9b472cdce2723d05b9226ddd9db1b0f3)
with [b5b5881e](https://github.com/cohesivesystems/cohesive/commit/b5b5881e2d21dbcf0c2d41bf54a5dbfe8b00fcfe).
The [prior acquisition benchmark](../acquisition/README.md) supplies both
baselines. Each session runs the original fixture with conventional C#,
Cohesive C# and Lean/Rust. The C# policies stay fixed across sessions.
Indexed and grouped refer to Rust's dependency strategy. The two Lean
artifacts, four-reader bound, source bindings, indexes and page budgets
are unchanged from the corresponding prior runs.

[Qualification](benchmark.py) runs the same CLI recovery scorer in debug
and release. The original observer counted only bare `BEGIN` statements.
The first attempt therefore failed its shared lookup check before timing.
For changes, the observer now requires the exact combined
`BEGIN ISOLATION LEVEL READ COMMITTED` command. The one-transaction
requirement, both fault controls, lookup keys, pages, and supplemental
deliveries remain in force. See the [indexed](indexed-qualification.json)
and [grouped](grouped-qualification.json) qualification records.

The [indexed](indexed.json) and [grouped](grouped.json) timing records
use the [same .NET timer and verifier](../../ScaleCycles.cs) around each
operation, including the Rust pipe round trip. The source mutation,
statement reset and verification are outside the clock. Per policy the
schedule covers 30 publications and 504 changes across three arms and
two distributions. Every change checks both the document and exact write
set. The two moves in a cycle each affect a single root. Facility renames
can affect many pages. A cycle includes two moves and five renames.

### Reading the profiles

[Probes](phases.py) run separately on copies of the release worker using
the indexed flat fixture, including all five publications and 12 cycles.
The [baseline](before.json) and [resident](after.json) records retain
24 single-root moves each. These calls each contain a single page, so
their phase boundaries are unambiguous. Multi-page calls are excluded.
The probe hashes differ from the timed binaries. The .NET fixture,
artifact and database images match each corresponding clean run.

* The total spans the Rust delivery call, including commit. It excludes
  the .NET bridge and includes probe overhead.
* MongoDB preparation includes catalog verification and any initial
  handshake. The resident measurement covers the catalog check. PostgreSQL
  measures connect or checkout. The old shutdown timer covers MongoDB
  drain, while the resident worker drains once after the schedule.
* Admission includes transaction start, generation lock, pending-build
  test, root key verification and pinned index checks. Related acquisition
  includes decoding. Writes exclude commit. Values are elapsed client
  time and include network waits.

### Reproduce

Follow the [prerequisites](../Benchmark.md#reproduce) and run from
the cohesive-evals root. Supply a local SDK repository containing the
pinned revisions. The recorded run reused the already qualified C#
controls from the acquisition benchmark. The runner checks their hashes.

```sh
set -e
export PYTHONPATH=.
wide=relations/sequence/materialized-view/twelve/lean-rust
dir="$wide/incremental"
sdk=/path/to/cohesive
out=$(mktemp -d)
python3.13 -B "$dir/benchmark.py" build "$sdk" "$out"
python3.13 -B "$wide/csharp.py" "$sdk" "$out/csharp"
for mode in indexed grouped; do
    python3.13 -B "$dir/benchmark.py" qualify "$sdk" "$out" --mode "$mode"
    python3.13 -B "$dir/benchmark.py" measure "$sdk" "$out" --mode "$mode"
done
```

The indexed evidence is in `debug/report.json` and `timed/report.json`
under the output directory. Grouped evidence uses the same paths under
`grouped/`. For separate profiling, supply completed indexed runs with
unused `probe` and `diagnostic` subdirectories. Run one at a time.

```sh
previous=/path/to/acquisition/output
python3.13 -B "$dir/phases.py" "$previous" "$out/before.json"
python3.13 -B "$dir/phases.py" "$out" "$out/after.json" --resident
python3.13 -B "$dir/test_session.py"
python3.13 -B "$dir/results.py" --write
```
