# Ranked picking with bounded SDK lookup and related methods

**No page-size errors. The scoped mapping was surfaced but unused.** [Event 19](ranked/cohesive-mcp/events.jsonl.gz) returned the two exact `ReadTable` overloads plus the related `ReadTables` signature and summary. The author did not look up that method or its builder and kept [three explicit mappings](ranked/cohesive-mcp/submission.patch#L51).

| [Observed](report.json) | #174 | Fresh MCP |
|---|---:|---:|
| Growth tokens | 44,791 | 40,292 |
| Positive input growth | 35,706 | 29,816 |
| Output tokens | 9,085 | 10,476 |
| Seconds | 241.9 | 268.9 |
| Shell commands | 20 | 23 |
| MCP calls | 26 | 21 |
| Lookups returning exact hits | 8 | 7 |
| Empty pages | 2 | 1 |
| Invalid page sizes | 8 | 0 |
| Stale workspace failures | 0 | 4 |

The fresh author used the default page size or requested 10. After edits, events 44–47 tried to look up testing APIs before refreshing the workspace. All four returned the same stale-input error. The [report](report.json) counts failed calls separately from empty pages. No shell commands inspected package archives this time, compared with three in #174.

Growth fell by 4,499 tokens (10.0%). Input growth fell by 5,890, while output rose by 1,391. The meter showed 19,666 when the first application edit completed (event 29), compared with 23,474 at event 34 in #174. These cumulative readings include calls that also attempted a build. The fresh session took 26.9 seconds longer. This pair does not isolate a causal effect.

## Where the stock check ran

The first attempt used typed `GroupBy`, `Sum` and `All`. At event 36 the host rejected the cast in `stock == null ? 0L : (long)stock.Units` while building the query. The final [typed relation](ranked/cohesive-mcp/submission.patch#L128) filters orders and joins assignments, lines and stock, using zero for missing stock. [LINQ in the application](ranked/cohesive-mcp/submission.patch#L107) groups by order and SKU and checks the ticket total and stock coverage.

The [executed plan](ranked/cohesive-mcp/plan.json) returned 208 ticket lines for the initial A page. [#174](../growth-13/ranked/cohesive-mcp/plan.json) returned 104 eligible orders after two database aggregates. Both applications sorted by priority and ordinal ID and took 50. The fresh plan came from a separate restore with PostgreSQL JSON auto_explain that reproduced the primary grade.

In a separate [unscored check](cast-check.json), we applied [#174's patch](../growth-13/ranked/cohesive-mcp/submission.patch#L142) to two copies of the same starter. Each compiled and ran `--migrate-only` against a fresh restore. The original `stock == null ? 0 : stock.Units` succeeded. Replacing only that conditional with the explicit long form reproduced `authoring.expression.conversionUnsupported` on the false branch. Neither submission was edited.

## Qualification

Both reconstructed submissions passed 15 ranked checks over 120 orders, seven exclusions, 310 retained cancellation checks, 3,452 offline comparisons and their own tests. The fresh [submitted checks](ranked/cohesive-mcp/submitted-tests.json) ran on another restored copy.

Rebuild the comparison from the repository root without starting a new session.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-related-report /tmp/ranked-related.json
cmp /tmp/ranked-related.json "$d/evidence/growth-14/report.json"
```

## Precommitted protocol

Compare one fresh Cohesive MCP session against [#174](../growth-13/). Change only the [MCP lookup tool](https://github.com/cohesivesystems/cohesive/pull/660). Keep the [neutral task](../growth-08/ranked-task.md), [application inputs](../growth-13/inputs.json), SDK 16d62e36, database, model, controller, exporter, workspace guidance, external PostgreSQL example, 60,000 growth tokens and 45-minute ceiling fixed. Prior solutions, preflight results and implementation suggestions stay outside the author workspace. No retries.

Compare limit failures, successful lookups and empty results. Distinguish receiving a related signature from following it and using scoped mappings. Record implementation choice, both grouping levels, stock coverage, ranking location, growth and elapsed time. Freeze and reconstruct the patch before independent ranked, exclusion, retained cancellation, offline and submitted checks. Inspect an executed plan from another restore. One pair cannot separate sampling variation from the two lookup changes.

The [preflight](lookup-probe.json) captures the published schema and a ReadTable lookup outside the author session. Its results are excluded from author usage.
