# High-fanout incremental Load Search

[Results](Results.md) · [Runtime PR](https://github.com/cohesivesystems/cohesive/pull/1166) · [Benchmark issue](https://github.com/cohesivesystems/cohesive-evals/issues/477)

**Grouped refresh improved most on the 200-owner rename**, from
39.61 to 26.54 ms (33%). The 4,451-owner rename fell from 491.21
to 421.69 ms (14%). On that larger rename conventional C# took
423.48 ms and Cohesive C# took 385.45 ms in the same session.

In the separate PostgreSQL duration traces, grouped owner discovery
for 4,451 roots fell from 76.81 to 10.15 ms. One declaration and
91 bounded fetches replaced 91 membership searches. Combining grouped
writes reduced 180 calls to 90. Server execution time for those writes
in the clean runs actually rose from 75.4 to 81.8 ms. Fewer round trips
and cheaper membership reads help explain why the client still improved.
The two changes were measured together.

Indexed results varied. The busiest skewed rename fell from 439.47 to
382.21 ms, while flat rose from 24.07 to 27.00 ms. Cohesive C# changed
from 424.81 to 373.49 ms skewed and 21.02 to 24.85 ms flat in those
sessions. These data do not establish an independent timing gain for
skipping temporary indexed owner pairs. They also do not establish a
rebuild speedup. Compare each policy against its own baseline and controls.

## Execution and verification

The [previous worker](../incremental/README.md) reused connections across
deliveries. A grouped Facility rename still queried the membership arrays
again after each page of 50 owners. Grouped refresh also wrote documents
and reconciled dependencies in separate statements.

[7dd392e6](https://github.com/cohesivesystems/cohesive/commit/7dd392e62e254fc33743b5104aa8d00ffaea6f1b)
opens one forward-only PostgreSQL cursor over grouped membership inside
the delivery transaction. The generation lock protects those memberships.
The cursor yields a page of ordered owner IDs at a time, including a final
empty fetch. PostgreSQL may still sort all matches or spill to disk.
The worker reads current documents and related rows separately and writes
each grouped page with a single data-modifying CTE. Indexed source queries
retain keyset seeks. A lookup at the end of an indexed path can skip
allocating owner pairs. Intermediate ownership is still propagated.

The [qualification wrapper](fanout.py) and [SQL observer](Cursor.cs.inc)
use the prior release and debug gates. The observer checks the grouped
declaration and its actual key binds, each bounded fetch, the point-read
and source batches, the grouped write and the enclosing transaction.
Grouped traces have empty `cursors` because a portal has no keyset
parameter. The logical comparison ignores only those obsolete reverse
cursor values in addition to the existing allowance for independent
MongoDB read order. The actual owner pages, data keys, limits, terminal
empty fetch and recovery outcomes must still match. Indexed traces
retain the keyset checks. See the [grouped](grouped-qualification.json)
and [indexed](indexed-qualification.json) records.

## Measurement

Compare [b5b5881e](https://github.com/cohesivesystems/cohesive/commit/b5b5881e2d21dbcf0c2d41bf54a5dbfe8b00fcfe)
with the new SDK using the same [resident worker](../incremental/resident.rs),
Lean artifacts, four-reader configuration, .NET timer, C# controls,
PostgreSQL and MongoDB images and source indexes. The new
[grouped](grouped.json) and [indexed](indexed.json) sessions run
sequentially. The policy refers to Lean/Rust. Both C# controls keep their
original bindings. Each session verifies 30 publications and 504 changes
across three arms and two distributions. The fixture checks the exact
document and write set before accepting each sample.

Each cycle contains two single-root moves and five Facility renames.
The busiest Facility has 200 owners on flat data and 4,451 under skew.
The client timer includes the Rust pipe round trip and excludes source
mutation, verification and statement accounting. PostgreSQL statement
counters include only top-level calls. A combined write is charged once.
The maximum of twelve samples is sensitive to scheduling noise.

### Cursor evidence

The matched fixture reads top-level `pg_stat_statements` counters.
Those records include `DECLARE` but omit the individual `FETCH` calls.
Declaration time alone would understate grouped discovery cost, and
total statement counts would favor the cursor by construction. The
matched tables report only comparable write counters.

[trace.py](trace.py) replays the complete grouped worker schedule on
fresh databases with PostgreSQL duration logging and no parameter values.
The worker, verifier, artifact and database images must match the clean
run. Each trace runs alone and checks all 84 changes per distribution,
including the terminal empty seek or fetch. It retains per-command
durations for the owner SELECTs or for the cursor declaration and fetches.
These are server statement or execute durations. They exclude client
round trips and separate parse and bind messages. Logging affects timings.
The diagnostic is independent of the three-arm client comparison.

* Flat traces [before](before-flat.json) and [after](after-flat.json)
* Skewed traces [before](before-skew.json) and [after](after-skew.json)

## Reproduce

Use the [original prerequisites](../Benchmark.md#reproduce). From the
cohesive-evals root supply an SDK checkout containing the pinned revisions.
The recorded runs reused the verified C# control build. The runner checks
the archived sources and provider images.

```sh
set -e
export PYTHONPATH=.
wide=relations/sequence/materialized-view/twelve/lean-rust
dir="$wide/fanout"
sdk=/path/to/cohesive
out=$(mktemp -d)
python3.13 -B "$dir/fanout.py" build "$sdk" "$out"
python3.13 -B "$wide/csharp.py" "$sdk" "$out/csharp"
for mode in grouped indexed; do
    python3.13 -B "$dir/fanout.py" "$mode" "$sdk" "$out"
done
for mode in grouped indexed; do
    python3.13 -B "$wide/incremental/benchmark.py" measure "$sdk" "$out" --mode "$mode"
done
```

Indexed evidence is in `debug/report.json` and `timed/report.json`
under the output directory. Grouped evidence uses those paths under
`grouped/`. Run the duration traces separately, using
the prior completed [resident benchmark](../incremental/README.md)
for the baseline binaries, then audit the committed evidence.

```sh
previous=/path/to/previous/output
for shape in flat skew; do
    python3.13 -B "$dir/trace.py" "$previous/grouped/timed" "$out/before-$shape" "$shape"
    python3.13 -B "$dir/trace.py" "$out/grouped/timed" "$out/after-$shape" "$shape" --portal
done
python3.13 -B "$dir/test_fanout.py"
python3.13 -B "$dir/report.py" --write
```
