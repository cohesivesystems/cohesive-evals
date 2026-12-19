# Provider batching for twelve-input Load Search

[Results](Results.md) · [Runtime PR](https://github.com/cohesivesystems/cohesive/pull/1162) · [Benchmark issue](https://github.com/cohesivesystems/cohesive-evals/issues/471)

**Related PostgreSQL reads fell from 16,000 to 4,000 statements per
100,000-load publication.** Both layouts returned the same number of
related SQL rows as their respective baselines on every operation.
Each replacement returned 1,105,898 rows flat and 1,094,324 skewed.
Both sessions passed verification, covering 60 publications and 1,008
changes across three arms.

Median indexed replacement time fell 19% flat (15.90 to 12.86 s)
and 24% skewed (15.39 to 11.71 s). The current Cohesive C# control took
12.20 and 11.44 s. Grouped replacements fell 37% on both distributions,
but still generated 875 and 770 MiB of WAL. See the
[grouped write investigation](https://github.com/cohesivesystems/cohesive/issues/1159).

The busiest indexed skewed update fell from 733 to 404 ms. The flat
indexed cycle rose from 344 to 355 ms. Moves still took 24 ms flat
and 19 ms skewed compared with 5 and 3 ms for Cohesive C#. Profiling
the cost of opening and closing PostgreSQL and MongoDB clients on each
delivery would help explain this gap.

These are separate sessions, with visible variation in the C# controls.
For example, flat Cohesive C# indexed replacements increased from 9.15 to
12.20 s. The client timings include both batching and concurrent reads.
Attributing the observed change to either optimization individually
would require separate runs. PostgreSQL execution time for indexed
acquisition rose slightly despite lower client latency.

## Design

Both runs use the [twelve-input contract](../../task.md) and the
[100K indexed benchmark](../Benchmark.md). Compare each profile with its
[previous session](../strategies/README.md) on e7bfbc22. Both new sessions
use [41001b4f](https://github.com/cohesivesystems/cohesive/commit/41001b4f9b472cdce2723d05b9226ddd9db1b0f3),
the same release worker, and the same C# bindings and SDK pin. The
[Lean model](../Search.lean) and physical source bindings are unchanged.
The qualification script appends the previous dependency policy plus
`(concurrentReads := 4)` to the Lean export in its private copy.

1. The PostgreSQL transaction reads the roots and retains the generation
   lock. Its next statement contains seven independently limited branches
   for Stops, shipments, tracking events, dispatch notes, carriers, customers
   and equipment. A tag identifies the destination even if rows interleave.
2. Once those inputs are admitted, the PostgreSQL equipment-type batch and
   three MongoDB collection reads can overlap. The runtime uses distinct
   keys and probes one past the per-input cap of 100 rows. Empty branches
   have a zero limit and unused providers need no request.
3. The host waits for the group before projecting and writing. One
   PostgreSQL statement shares a snapshot across its branches. Independent
   MongoDB reads and later PostgreSQL statements still have separate
   observations. The benchmark holds sources stable during builds.

Indexed routing assumes reliable delivery including both images of a move.
Grouped storage keeps reverse memberships in PostgreSQL. The seven
additional ordinal indexes, workload, PostgreSQL and MongoDB images, .NET
timer, fault injection and independent document and write checks are the
same across sessions. Both C# controls rerun in each session. Each
distribution includes one initial publication, four replacements and
twelve seven-delivery cycles. Only one timed operation runs at a time.

The [observer](Inputs.cs.inc) checks SQL tags, source identity and parameter
positions before sending the observed keys and limits through the original
per-input checks. The flat MongoDB command log can interleave collections.
For this one redundant list the comparison ignores completion order.
Per-collection key batches, reverse cursors, page boundaries, generation
state and fault verdicts must still agree exactly. Qualification records
cover [indexed](indexed-qualification.json) and [grouped](grouped-qualification.json)
routing. Each release CLI repeated the debug scorer and both negative
controls before timing. The [indexed](indexed.json) and [grouped](grouped.json)
reports retain the actual statement counters and release verdicts.

## Reproduce

Use the [original prerequisites](../Benchmark.md#reproduce) and a local
SDK repository with both the C# and Lean/Rust revisions. Run from the
cohesive-evals root with an unused output directory.

```sh
set -e
export PYTHONPATH=.
wide=relations/sequence/materialized-view/twelve/lean-rust
dir="$wide/acquisition"
sdk=/path/to/cohesive
out=$(mktemp -d)
python3.13 -B "$dir/qualify_batch.py" build "$sdk" "$out"
python3.13 -B "$wide/csharp.py" "$sdk" "$out/csharp"
python3.13 -B "$dir/qualify_batch.py" qualify "$sdk" "$out"
python3.13 -B "$dir/qualify_batch.py" grouped "$sdk" "$out"
python3.13 -B "$wide/measure.py" "$out/csharp" "$out/release" "$out/checked" "$out/timed"
python3.13 -B "$wide/measure.py" "$out/csharp" "$out/release" "$out/grouped/checked" "$out/grouped/timed"
```

The indexed outputs are `debug/report.json` and `timed/report.json`
under `$out`. Grouped outputs have the same names under `$out/grouped`.
Audit the committed evidence and regenerate the tables with

```sh
python3.13 -B "$wide/test_evidence.py"
python3.13 -B "$wide/test_performance.py"
python3.13 -B "$wide/dependencies/test_comparison.py"
python3.13 -B "$wide/strategies/test_routes.py"
python3.13 -B "$dir/test_batch.py"
python3.13 -B "$dir/comparison.py" --write
```
