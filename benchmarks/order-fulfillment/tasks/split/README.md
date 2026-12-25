# Split fulfillment across two picker pages

[Issue #126](https://github.com/cohesivesystems/cohesive-evals/issues/126) · [Writer contract](task.md) · [Independent page and allocation oracle](split_oracle.py)

At the frozen checkpoint, both warehouses had a full 50-order page. Real PostgreSQL and Elasticsearch archives preserved those pages, the unaffected historical warehouse H, and three earlier reassignment reviews. All three fresh participants used the same budget. Conventional and Cohesive + MCP stopped without an application change. Cohesive code-only added a warehouse schema inspection program. None implemented the allocation read for an existing order.

All three completed references passed 26 comparisons of both full indexed and public pages. The grader changed priority across both cutoffs, removed local stock, held and released the order, moved its last A line while publication was paused, restarted the app and resumed indexing. Sixteen seeded mutation groups followed. H retained its original document version, and line-location changes produced no extra ownership reviews.

Conventional uses a correlated sum for global completeness, then groups the local lines by SKU and checks stock in SQL. Cohesive reuses its original typed relation for completeness and stock coverage. A PostgreSQL line mapping supplies the effective location for both the picking relation and a second typed relation that sums allocation units. Both references retain the original search worker and extend its PostgreSQL invalidation function to account for former and current locations. The comparison does not measure an SDK-managed invalidation pipeline.

Both native arms exhausted the 128 states and 1,152 transitions in a bounded two-line model, ran 64 deterministic 32-step schedules with Assurance and Simulation, and caught a planted defect that dirtied only the new location. The independent unit tests covered a one-site shortage, global incompleteness and returning a line to its default location. The wire workload independently exercised PostgreSQL and Elasticsearch.

To reproduce, use repair.py with an arm's checkpoint source, name and output directory. Pass that output, its checkpoint archive and an evidence filename to verify_split.py, with --sql pointing to the generated split-migration.sql.
