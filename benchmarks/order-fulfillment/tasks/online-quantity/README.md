# Online quantity migration

[Issue #361](https://github.com/cohesivesystems/cohesive-evals/issues/361) · [Participant request](task.md) · [Qualification evidence](results.json) · [Previous checkpoint](../incremental-publication/README.md)

This is a development branch after #359. The three trusted reference upgrades share the same scanner protocol, backfill and independent page checks. The v1 graph, prior grades and SDK pins stay frozen. There are no fresh model trials or token estimates.

## What changed

[Expand](expand.sql) adds nullable bigint columns. A missing value represents an unconverted whole quantity. Scanner inserts and column-specific updates multiply **after** widening. Even a repeated assignment of 1 replaces 375 thousandths with 1,000. A precise write changes only the new column. A trigger maintains a conservative display in the old column. PostgreSQL serializes competing updates to each row. Writers must target one representation at a time. A transaction rollback restores both.

[Backfill](backfill.sql) locks up to 512 pending records per transaction and skips locked rows. Non-null records are durable checkpoints. A caller must retry while nulls remain, since an empty unlocked batch can mean another transaction holds the remaining rows. The bounded fixture runs a second pass and verifies both tables. [Concurrent indexes](indexes.sql) retain the legacy access paths and cover the new columns.

Both Alchemy applications use the same [HTTP handlers](quantities.ts) and scaled SQL aggregate in the catalog. Cohesive keeps its C# relation, changes the [PostgreSQL adapters](cohesive.sql) to return integer thousandths, and registers [HTTP handlers](Quantities.cs). See [upgrade](grade_quantity.py) for the exact changes to the frozen application trees.

| Reference | Application lines added / removed | Shared migration SQL | Additional deployment code |
| --- | ---: | ---: | --- |
| Raw SQL Alchemy | 32 / 3 | 67 | — |
| Native Alchemy | 32 / 3 | 67 | — |
| Cohesive | 38 / 1 | 67 | 10 SQL and 33 Python lines |

Physical lines include blanks and comments. All arms use the same three index declarations for parity. Counts exclude the grader, inherited code and SDK internals. No participant tests changed. The [five grader tests](test_quantity.py) are separate. These measures describe the reference changes and carry no scoring weight.

## Live checks

1. Restore each verified historical database. Recreate #359 with 65,536 additional orders, start its unchanged binary and verify all 259 Elasticsearch pages. Expand under the running application, commit one batch, accept a scanner update and stop the old host.
2. Install the new version against the same stores. Check an imported line and an unconverted line, write 375 thousandths and repeat the legacy display value. Verify exact eligibility by HTTP and Elasticsearch. Leave a separate fractional edit in place, restart and replay the migrations.
3. Run the remaining conversion with both writers active. Sample pending line counts before the worker, after progress and after the writes. Require pending rows on both sides. Correct a precise row via the scanner and change a separate still-unconverted row. Drain the worker queue, verify complete conversion and restart again. Check the surviving exact and legacy values.
4. Meter a separate cold start and sparse edits with the #359 counters. Demand of 375 plus 625 must qualify. Supply of 624 for the second SKU must exclude the ticket. Check repeated scanner writes for both tables, rollback, invalid inputs, maximum integer widening, restoration and transfer. Compare both sides of the move within a shared two seconds and recheck all documents.

The scope is online database conversion with application restarts. It does not measure continuous HTTP availability during process replacement, simultaneous old and new publisher processes or a crash mid-transaction. The scanner is a direct PostgreSQL client. Picker responses retain IDs and priorities. The v2 API exposes the exact quantities. The historical records come from a completed import. Telemetry remains a separate change.

## Results

| Reference | Result | Sparse reads / 48,000 | Max scanner ms | Max visibility ms | Migration tuple operations | Sparse tuple operations |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Raw SQL Alchemy | Pass | 15,248 | 6.264 | 217 | 134,695 | 41 |
| Native Alchemy | Pass | 14,778 | 2.406 | 272 | 134,725 | 42 |
| Cohesive | Pass | 26,753 | 3.216 | 161 | 269,374 | 68 |

Scanner observations are server-side update durations including trigger work, excluding connection and commit time. Each uses a 500 ms lock timeout and a 500 ms duration check. The third and fourth samples occur during active backfill. PostgreSQL tuple operations sum insert, update and delete statistics on user tables, including publication queues, polling metadata and rolled-back work. They are diagnostic and exclude index maintenance and WAL. Migration and sparse windows are separate. One live run per reference cannot establish a latency ranking.

## Development findings

* The first raw Alchemy upgrade returned correct pages but used 745,711 scan entries, including 734,810 sequential line reads. The former covering index omitted the new column. The shared index migration restores the bounded plan. Both Alchemy arms inherit the same publication SQL, so this task gives little evidence about differences between their order runtimes.
* The pinned Cohesive SDK refused to reuse a retained projection with changed source bindings. The [deployment step](promote.py) builds a second target, waits for Active and atomically moves the public read alias. It leaves the previous capture installed for the rollback window, adding write traffic. A production deployment still needs to retire it and manage future alias promotions. See [Cohesive #1056](https://github.com/cohesivesystems/cohesive/issues/1056). No internal control rows were rewritten.

## Reproduction

Start in this directory with Python 3.13, Docker and the private ROOT and OUT trees prepared by the [#359 reference instructions](../incremental-publication/README.md#reproduction). The runner checks the reference tree and import dump digests before overlaying the upgrade in an isolated container. It is specific to the three reference implementations, including their queue names and progress markers. Keep it outside participant workspaces.

```sh
python3.13 -m unittest discover -s .
for arm in alchemy cohesive-mcp alchemy-native; do
  python3.13 grade_quantity.py "$arm" "$OUT/$arm" \
    "$ROOT/stages/search-cutover/$arm/evidence/$arm" "$OUT/quantity-$arm.json"
done
```
