# Incremental publication under a shared database budget

[Task #359](https://github.com/cohesivesystems/cohesive-evals/issues/359) · [Participant request](task.md) · [Live verifier](incremental.py) · [Evidence](results.json)

A picker still needs a complete top-50 page two seconds after a correction. Checkout shares the same PostgreSQL instance. The business cost is repeated database work on unrelated orders. Any language, storage mapping or capture mechanism can pass.

This is an experimental branch immediately after [search cutover](../search-cutover/task.md). It leaves the frozen v1 sequence and [original scores](../../campaigns/warehouse-capture-351/results.csv) intact. Qualification uses the existing application code at cutover and the completed import database for each configuration. The harness adds the scale fixture, then publishes into a fresh cluster and restarts the application against those same stores. It does not simulate an in-place upgrade of an already active physical binding. That would require separate generation and migration checks.

## Acceptance

1. Add 65,536 packed orders in 256 locations to the carried 1,144 orders used by ranked picking and import. Load one assignment and line per new order, with one stock record per new location. Vacuum and analyze the disposable database. Run migrations twice. The Cohesive reference retains its startup migration. All candidates supply an explicit upgrade.
2. Publish on demand within 180 seconds. Compare all 259 documents with independently generated expectations using the existing [ranked page oracle](../../../../cohesive_evals/oracles/queries.py) and prior cutover facts. Shut the application down and sample PostgreSQL statistics.
3. Restart with no new publication request. Verify Active and an Elasticsearch read through the picker endpoint. Include two idle seconds. Commit stock loss, replenishment, a line quantity mismatch, repair, a move and a promotion. Each must converge through HTTP and Elasticsearch within two seconds. The move has one deadline for both locations. Check the full set of documents again and verify the historical picker page.
4. Stop the host to flush pooled PostgreSQL backends and sample counters again. Sum increases in `pg_stat_user_tables.seq_tup_read` and `pg_stat_user_indexes.idx_tup_read` across user relations. This counts sequentially scanned rows and index entries, including index-only scans. Heap fetches through indexes are not charged twice. Include triggers, application metadata, the external writer, auxiliary tables and startup work. Reject missing relations, regressing counters, disabled statistics, changed reset epochs and empty samples.

The 48,000-entry allowance leaves room for several indexed joins across seven affected pages of 256 tickets each, but a single sweep of 65,536 rows exceeds it. This measures logical scan work. Physical disk I/O is outside this score. The controlled cluster is dedicated to one participant. Counts vary with plans, statistics, vacuum and polling frequency. This is a trusted benchmark and does not protect against deliberate counter manipulation.

Behavior is a prerequisite for the budget grade. Keep build, migration, startup, fixture errors, named behavioral failures and budget failures separate. A stale implementation cannot get efficiency credit by doing no work. This task adds checks to the earlier contracts. Score the original cutover verifier separately for maintenance overlap and disconnected reads.

## Reference qualification

| Configuration | Scan entries | Initial publication | Slowest correction | Result |
| --- | ---: | ---: | ---: | --- |
| Raw SQL Alchemy | 8,595 | 2.076 s | 241 ms | Pass |
| Native Alchemy | 9,100 | 2.115 s | 285 ms | Pass |
| Cohesive | 13,488 | 2.689 s | 235 ms | Pass |

The table shows the first qualification run. A second run from fresh restores passed at 8,487 raw SQL Alchemy, 9,019 native Alchemy and 13,464 Cohesive scan entries. Between runs we tightened the 180-second boundary check and classified an unavailable document batch after activation as a behavioral failure. The differences in milliseconds do not establish a latency ranking. Both TypeScript references use the same [trigger and dirty queue implementation](https://github.com/cohesivesystems/cohesive-evals/tree/9554b0f5/benchmarks/order-fulfillment/campaigns/alchemy-warehouse-340) with different inherited order lifecycles. Both passed with the shared [index migration](indexes.sql) and no TypeScript changes.

Cohesive also needed a [query change](cohesive.patch). Restrict the inputs to the line aggregate before grouping, and scope stock to the requested location. This lets the SDK infer the stock route. The ordinal indexes support the actual text comparisons. In a development run on that query with only the first three indexes, the grader counted 1,249,404 scan entries, including 935,200 sequential line reads. Adding the two ordinal line and stock indexes brought the count under budget. See [SDK #1052](https://github.com/cohesivesystems/cohesive/issues/1052).

The scan control adds one forced sequential read in a separate database connection to the otherwise qualified raw SQL reference. It returned correct pages but failed at 75,337 entries. The stale control drops its line trigger and fails at `converge-W37` on the quantity change.

## Replay of existing submissions

All 15 [frozen cutover submissions](../../campaigns/warehouse-capture-351/results.csv) were written before the read budget was introduced. Each received its own original source, patch and database, with no reference migration. All ten TypeScript submissions and three Cohesive submissions met the new page checks but exceeded the budget. Two Cohesive implementations missed the first stock change. No implementation earned a pass in this retrospective replay.

| Original starter | Passed page checks | Passed budget and pages | Median entries among correct runs |
| --- | ---: | ---: | ---: |
| Raw SQL Alchemy | 5/5 | 0/5 | 3,814,276 |
| Native Alchemy | 5/5 | 0/5 | 4,279,996 |
| Cohesive | 3/5 | 0/5 | 1,843,885 |

The first raw SQL submission recomputed the network on a timer. Its sequential line reads alone reached 1,135,600. The three Cohesive index implementations identified the affected inputs, but rebuilding the selected pages still performed broad joins. The two missed deadlines have no efficiency score. Trial 3's earlier Elasticsearch maintenance failure remains on its original record. This workload does not inject that outage.

These observations measure how existing code handles scale. They cannot predict fresh author performance with an explicit budget. The next independent change in [#361](https://github.com/cohesivesystems/cohesive-evals/issues/361) targets an online units migration with overlapping writer versions and follow-on telemetry. Measure observable regressions, lock waits and repair effort regardless of whether code uses SQL or an SDK.

## Reproduction

Run with Python 3.13 and the pinned Docker images in [results.json](results.json). Use a fresh interpreter per command. The paths below start in this task directory. ROOT is the private [#351 campaign workspace](../../campaigns/warehouse-capture-351/README.md) with the same verified handoffs, package feed, control sources, patches and Docker images. Each PARENT contains the arm's completed historical import dump and checkpoint. Do not expose the grader or solutions to the author.

```sh
mkdir -p "$OUT"
# Copy the published reference sources from the #351 control setup.
for arm in alchemy alchemy-native cohesive-mcp; do
  cp -R "$ROOT/controls/1-search-cutover-$arm/work" "$OUT/$arm"
done
# Restore the pinned packages if the control's disposable local feed was removed.
if [ ! -d "$OUT/cohesive-mcp/packages" ]; then
  cp -R "$ROOT/trees/search-cutover/cohesive-mcp/work/packages" "$OUT/cohesive-mcp/"
fi
patch -d "$OUT/cohesive-mcp" -p1 < cohesive.patch
for arm in alchemy alchemy-native cohesive-mcp; do
  parent="$ROOT/stages/search-cutover/$arm/evidence/$arm"
  python3.13 grade_incremental.py "$arm" "$OUT/$arm" "$parent" "$OUT/$arm.json" --mode reference
done
for mode in scan stale; do
  python3.13 grade_incremental.py alchemy "$OUT/alchemy" \
    "$ROOT/stages/search-cutover/alchemy/evidence/alchemy" "$OUT/$mode.json" --mode "$mode"
done
python3.13 replay.py "$ROOT" "$OUT/panel"
python3.13 -m unittest discover -s .
```

For a new submission use `python3.13 grade_incremental.py ARM WORK PARENT RESULT`. The default candidate mode never applies the reference indexes or source patch. The additional indexes and the query change are part of the reference solutions. The reference, scan and stale modes are reserved for trusted controls.
