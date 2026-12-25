# Choosing a reverse strategy for Load Search

[Results](Results.md) · [SDK change](https://github.com/cohesivesystems/cohesive/pull/1158) · [Benchmark issue](https://github.com/cohesivesystems/cohesive-evals/issues/468)

**Use indexed lookups for this fixture when the owner delivery contract
holds.** Relative to the prior ordered-edge run, median Lean/Rust
replacement time fell from 26.70 to 15.90 seconds flat and from 24.98 to
15.39 seconds skewed. WAL fell by roughly two thirds to 160.19 and 159.54
MiB respectively. None of the ten indexed builds wrote reverse memberships.
Cohesive C# still completed the same replacements in 9.15 and 9.76 seconds
in the indexed session.

The busiest skewed update took 733 ms at the median with indexed routing,
compared with 1,024 ms in the edge session. Single moves went from 22 to
25 ms. The C# controls also varied across sessions. The small updates
do not show a uniform benefit.

**Keep ordered edges as the general default.** Grouping reduced the
number of membership rows per publication from 800,000 to 100,000.
However, the grouped insert statement alone generated 682.19 MiB of WAL
flat and 577.83 MiB skewed at the median. Total replacement WAL rose to
874.79 and 769.68 MiB. The grouped table uses GIN with fast updates
disabled. These counters include all work under the statement.
[Follow-up #1159](https://github.com/cohesivesystems/cohesive/issues/1159)
tracks how to isolate the index cost.

## Protocol

This is the [twelve-input 100K comparison](../Benchmark.md) with a change to
the physical placement only. [SDK e7bfbc22](https://github.com/cohesivesystems/cohesive/commit/e7bfbc22f63e6180fca485541970585beb70a5a8)
provided both new Lean/Rust deployments. [The original model](../Search.lean)
is copied intact. [Qualification](qualify_routes.py) appends one argument
to the final `exportBackfill` call in a private build directory.

| Session | Lean deployment argument | Reverse path |
|---|---|---|
| [Previous edges](../dependencies/performance.json) | Omitted | Ordered rows per distinct input, request and load |
| [Indexed](indexed.json) | `(dependencies := .indexed .reliableBothImages)` | Current referencing rows, with ordered fallback |
| [Grouped](grouped.json) | `(dependencies := .grouped)` | Indexed array of distinct requests per load |

The indexed profile requires reliable, retried delivery of every change,
including both images of moves. A late move can leave the previous owner
stale until its change arrives. The schedule provides those deliveries.
The indexed profile used all seven source routes. The three direct Load
references resolve carriers, customers and equipment. The Stops table
identifies Facilities. The equipment, carrier and customer joins resolve
equipment types, profiles and preferences. The three MongoDB targets need
no reverse query in MongoDB. This fixture has no unsupported paths.
Partial selection and fallback depend on the physical bindings and indexes.

The [SQL observer](Routes.cs.inc) recognizes the exact reverse query shapes
and parameter positions, preserving the original transaction, cursor and
page checks. During fault injection it verifies generation membership for
the committed roots using grouped tokens or independent source reads on a
separate connection. Indexed checks require all seven pinned routes.
The baseline observer assumed individual edge rows, so running it unchanged
would report empty recovery memberships. The [indexed](indexed-qualification.json)
and [grouped](grouped-qualification.json) debug records must match the
original page and supplemental traces. The same four cases run again
against the release CLI. The worker, scorer, fault triggers, expected
documents, delivery sequence and write monitor are unchanged.

Each new session repeats both C# controls, with 30 publications and 504
changes across its three arms. Both use the additional ordinal indexes.
Each distribution has one first publication, four replacements and twelve
seven-change cycles per arm. The verifier checks exact documents and
write sets after each step. The [results](Results.md) report medians,
except for the single first publication. The timed process and database
restart between sessions. Differences between sessions include run-to-run
variation. The prior ordered-edge numbers are from SDK 129ed8c8.

## Reproduce

Use the [previous prerequisites](../Benchmark.md#reproduce) with a local
SDK repository containing the two pinned C# and Lean/Rust commits.
Run from the cohesive-evals root.

```sh
set -e
export PYTHONPATH=.
wide=relations/sequence/materialized-view/twelve/lean-rust
dir="$wide/strategies"
out=$(mktemp -d)
sdk=/path/to/cohesive
python3.13 -B "$dir/qualify_routes.py" build "$sdk" "$out"
python3.13 -B "$wide/csharp.py" "$sdk" "$out/csharp"
for mode in indexed grouped
do
  python3.13 -B "$dir/qualify_routes.py" "$mode" "$sdk" "$out"
done
for mode in indexed grouped
do
  python3.13 -B "$wide/measure.py" "$out/csharp" "$out/release" "$out/$mode/checked" "$out/$mode/timed"
done
```

For each mode the debug and timing records are `$out/$mode/debug/report.json`
and `$out/$mode/timed/report.json`. Check the committed records offline
and reproduce the Markdown tables with the following commands.

```sh
python3.13 -B "$wide/test_evidence.py"
python3.13 -B "$wide/test_performance.py"
python3.13 -B "$wide/dependencies/test_comparison.py"
python3.13 -B "$dir/test_routes.py"
python3.13 -B "$dir/results.py" --write
```
