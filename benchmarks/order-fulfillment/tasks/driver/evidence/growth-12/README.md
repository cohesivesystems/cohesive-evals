# Ranked picking with the MCP workspace capability index

**Full typed aggregation in the fresh session.** The author used [two typed groupings](ranked/cohesive-mcp/submission.patch#L119), registered [three read tables](ranked/cohesive-mcp/submission.patch#L176) and bound the result through the [existing PostgreSQL reader](ranked/cohesive-mcp/submission.patch#L83). [#172](../growth-11/ranked/cohesive-mcp/submission.patch#L41) used a parameterized Npgsql statement. Both computed eligibility in PostgreSQL.

| Decision | #172 | Fresh MCP |
|---|---|---|
| Sum repeated SKU lines | SQL grouped sum | `GroupBy` and `Sum(row => (long)row.Quantity)` |
| Stock at location | SQL left join and `coalesce` | Composite read key, `LeftJoin`, zero for a missing row |
| Ticket total and all SKUs covered | SQL `having` with sum and `bool_and` | Second `GroupBy` with `Where`, `All` and `Sum` |
| First location A request | [104 eligible orders](../growth-11/ranked/cohesive-mcp/plan.json) | [104 eligible orders](ranked/cohesive-mcp/plan.json) |

A separate PostgreSQL restore with JSON `auto_explain` reproduced the primary grade. The executed statement has two aggregates, including `BOOL_AND`. Both applications sort by priority and ordinal order ID in .NET before taking 50. The fresh plan's outer limit is the reader's overflow guard. It does not stop the database at 50. The reader follows the starter's effectively unbounded row and byte settings. This workload does not establish scalability.

| [Session results](report.json) | #172 | Fresh MCP | Change |
|---|---:|---:|---:|
| Growth tokens | 26,338 | 49,572 | +23,234 (+88.2%) |
| Positive input growth | 20,125 | 38,804 | +18,679 |
| Output | 6,213 | 10,768 | +4,555 |
| MCP calls | 3 | 9 | +6 |
| Shell commands | 14 | 26 | +12 |
| Elapsed seconds | 150.8 | 288.0 | +137.2 |

Input growth accounts for 80% of the added charge. The last usage update before the first application edit completed was 32,206 (event 27) versus 16,485 in #172 (event 19). These are cumulative readings. The fresh author edited via a shell command that also built the app, so the readings cannot isolate the cost of discovery or the index.

Both frozen submissions passed all 15 ranked checks over 120 orders, seven exclusions, 310 retained cancellation checks, 3,452 offline comparisons and their own suites. We reconstructed the fresh patch from the pinned checkpoint before grading. The report's zero edits counts only dedicated file-change events. The author edited via shell commands.

The [trace](ranked/cohesive-mcp/events.jsonl.gz) separates finding an example from using the API.

| Event | Observation |
|---:|---|
| 5 | `learn(topic="external-postgres")` returned the same telemetry example offered in #172. |
| 12 | The first `workspace` response included the index and reported two relation queries. |
| 15–24 | The author inspected package contents, Markdown and XML docs for reads, sums and text semantics. |
| 28 | The first application edit used two typed groupings. The build failed on a nonexistent bindings builder type. |
| 33 | Startup rejected a duplicate identity column mapping. The author moved the options to `Identity`. |
| 42–45 | After refresh, the index counted three queries. The author inspected `fulfillment/pick-list` and ran `check`. |

The example lookup preceded the first index response. This rules out that response as the trigger for the lookup. The trace cannot tell us whether seeing the index later influenced implementation. The [prior author](../growth-11/) never requested the example. Both sessions could choose SQL.

## Reproduction

The [server pins](pins.json) supplement [#172’s exact inputs](../growth-11/inputs.json). Before dispatch we compared the two published servers on the same export with a one-item page. The new server returned whole-snapshot counts even though both queries were outside that page. Removing the index recovered the original workspace payload. The guide version changed with the build, while guide content and example bytes matched.

Run from the repository root to audit both reports without another author session.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-index-report /tmp/ranked-index.json
cmp /tmp/ranked-index.json "$d/evidence/growth-12/report.json"
```

## Precommitted protocol

Run one fresh MCP author against [#172](../growth-11/) with the [neutral task](../growth-08/ranked-task.md), SDK `c59c6ab5`, starting source and database, exporter, model, controller, 60,000 growth tokens and 45-minute ceiling unchanged. Vary only the [MCP server](https://github.com/cohesivesystems/cohesive/pull/657). Check that the workspace output gains the index and that instructions, tool descriptions and inputs, default guide text and PostgreSQL example stay fixed. No extra prompt, tool requirement, prior implementations or retries.

Distinguish index receipt, example retrieval, attempted typed grouping and actual use. Check how the submitted application computes per-SKU demand, missing stock, ticket totals and all-SKU coverage. Full adoption requires both grouping levels and the coverage predicate in the typed relation. A database aggregate by itself is insufficient. Freeze the patch before grading. Retain the primary, exclusion, cancellation, offline and submitted suites, and compare token charges and tool use. One pair is descriptive.
