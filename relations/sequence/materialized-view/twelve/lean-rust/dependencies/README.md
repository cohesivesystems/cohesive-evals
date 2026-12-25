# Appending dependencies during Load Search builds

[Side-by-side measurements](Results.md) · [SDK #1155](https://github.com/cohesivesystems/cohesive/issues/1155) · [Benchmark #464](https://github.com/cohesivesystems/cohesive-evals/issues/464)

**Median Lean/Rust replacement time fell by 52% flat and 49% skewed.**
Each build still persisted 100,000 documents and 800,000 dependencies.
PostgreSQL spent 7.87 s flat and 7.32 s skewed on the dependency statement,
down from 35.82 s and 31.20 s. The change also removes conflict handling
for newly inserted documents. These timings include both changes.

The generation lock, unique ordered scan and transactional checkpoint
make prior owners impossible on a fresh page. Refresh still reconciles
every affected owner's edges, including requests for missing targets.
The flat update cycle rose 6% while the skewed cycle fell 14%. The C#
controls also moved in those directions. These observations do not
establish an incremental speedup.

Median replacement WAL fell 11% flat and 8% skewed. Lean/Rust still
writes about 2.8 times as much WAL as Cohesive C#, which resolves owners
through current source indexes. Retirement alone accounts for about
162–163 MiB per replacement and takes about one second. Grouping reverse
keys by owner is worth testing against this remaining cost. Such a test
needs to preserve bounded reverse reads, delayed changes, shared keys
and owners of missing matches.

## What stayed fixed

The [previous indexed run](../performance.json) supplies the baseline for
[the SDK change](https://github.com/cohesivesystems/cohesive/pull/1156).
This rerun uses the same [protocol](../Benchmark.md), including seven
supplemental ordinal indexes for all arms. We rebuilt and requalified
both C# controls and changed only the Lean/Rust SDK pin from
[bbd8e5a0](https://github.com/cohesivesystems/cohesive/commit/bbd8e5a0b9ffa80195656521c73a8047f0f1f28c)
to [129ed8c8](https://github.com/cohesivesystems/cohesive/commit/129ed8c8749040193e5e696cd4ccef40b40be186).
The separate [original-index investigation](https://github.com/cohesivesystems/cohesive/issues/1153)
is outside this comparison.

The [debug report](report.json) repeats the reference checks, the missing
equipment-type and move controls, and the nine supplemental deliveries.
The release CLI repeated all four schedules against the same artifact.
The [indexed report](performance.json) contains those release verdicts
and the resident measurements. The shared fixture verifies write sets and
documents after every step. Both runs cover 30 publications and 504
changes across the three implementations. Order alternates within a run.
Before and after come from separate sessions, so use the C# observations
to gauge run-to-run variability.

## Retirement experiment

A separate PostgreSQL 17 check compared the generation cascade with an
explicit dependency delete for the retiring scope followed by that
same cascade. Using the SDK table definitions, each trial recreated one
generation with 100,000 six-digit root IDs, empty JSON documents and
eight distinct inputs per root. Each input used 1,000 shared keys.
The inserts followed page, input and root order, with 50 roots per page.
Both tables were analyzed before deletion. The numbers below sum
`EXPLAIN (ANALYZE, WAL, FORMAT JSON)` execution milliseconds within
one transaction, excluding commit. This is a synthetic check of the
additional delete. The main benchmark uses the real documents and measures
the entire switch.

| Trial | Cascade (ms) | Predelete (ms) | Remaining cascade (ms) |
|---|---:|---:|---:|
| 1 | 997.190 | | |
| 2 | | 246.184 | 853.614 |
| 3 | | 176.419 | 756.872 |
| 4 | 989.695 | | |
| 5 | 1094.380 | | |
| 6 | | 194.554 | 934.386 |

Median cascade time was 997 ms. The extra delete still leaves the
document foreign key actions in place and took 1,100 ms combined at the
median. Three observations per variant provide little reason to add a
statement. Both indexed runs retain atomic cascading retirement.

## Reproduce

Use the [original prerequisites](../Benchmark.md#reproduce) from the
cohesive-evals root with both SDK commits available locally.

```sh
export PYTHONPATH=.
wide=relations/sequence/materialized-view/twelve/lean-rust
sdk=/path/to/cohesive
out=$(mktemp -d)
python3.13 -B "$wide/dependencies/candidate.py" "$sdk" "$out"
python3.13 -B "$wide/csharp.py" "$sdk" "$out/csharp"
python3.13 -B "$wide/measure.py" "$out/csharp" "$out/release" "$out/checked" "$out/indexed"
```

Compare `$out/debug/report.json` and `$out/indexed/report.json` with
`report.json` and `performance.json` here. To audit the checked-in records
and regenerate the tables, run the following commands.

```sh
python3.13 -B "$wide/test_evidence.py"
python3.13 -B "$wide/test_performance.py"
python3.13 -B "$wide/dependencies/test_comparison.py"
python3.13 -B "$wide/dependencies/compare_runs.py" --write
```
