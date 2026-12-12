# Fresh MCP session with integer aggregation

**No spontaneous typed aggregation in this run.** The [new reader](ranked/cohesive-mcp/submission.patch#L41) uses one parameterized Npgsql statement. PostgreSQL computes eligibility. The application orders by descending priority and ordinal order ID, then takes 50.

| Decision | [#171 author](../growth-10/ranked/cohesive-mcp/submission.patch#L81) | Fresh author |
|---|---|---|
| Repeated lines per SKU | LINQ in memory | SQL grouped sum |
| Location and SKU lookup, missing stock | Typed left join and zero fallback | SQL left join and `coalesce` |
| Ticket total and every SKU covered | LINQ sum and `All` in memory | SQL `having sum` and `bool_and` |
| Rows returned to .NET for initial A | 208 lines | [104 eligible orders](ranked/cohesive-mcp/plan.json) |

The [trace](ranked/cohesive-mcp/events.jsonl.gz) shows a workspace lookup at event 15 and the SQL reader at the first edit (22). Later calls inspected the workspace and model. No targeted example lookup or attempt to compile a typed aggregation appears. [#171](../growth-10/) retrieved the example at event 5. Its [separate typed replay](../growth-10/typed-replay/) used the same upgraded SDK as this run and also returned 104 orders. These observations distinguish discovery from feasibility. They do not explain the author's intent or measure query speed.

| [Session evidence](report.json) | #171 author | Fresh author |
|---|---:|---:|
| Growth tokens | 37,730 | 26,338 |
| Positive input growth | 27,588 | 20,125 |
| Output | 10,142 | 6,213 |
| Last charge before first application edit | 21,620 | 16,485 |
| MCP calls | 8 | 3 |
| Shell commands | 29 | 14 |
| Elapsed seconds | 253.5 | 150.8 |

Growth fell by 11,392 tokens (30.2%). Of that difference, 7,463 came from input growth and 3,929 from output. The authors chose different implementations and used different tools, so the difference cannot be attributed to the upgrade.

Both submissions passed 15 ranked checks over 120 orders, seven supplemental exclusions, 310 retained cancellation checks, 3,452 offline comparisons and their own tests. The fresh [frozen patch](ranked/cohesive-mcp/submission.patch) reconstructed the halted tree before grading. A separate restore with PostgreSQL `auto_explain` (JSON, analyze on, timing off) reproduced the ranked grade and captured the initial location A plan.

## Precommitted protocol

Can the author discover and use typed grouped aggregation with SDK [c59c6ab5](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-c59c6ab5)? Compare one fresh MCP-only session with [#171’s original submission](../growth-10/ranked/cohesive-mcp/submission.patch). Its [post-session replay](../growth-10/typed-replay/) establishes feasibility only. Do not expose that implementation, prior sessions or grading code to the author.

Keep the [neutral task](../growth-08/ranked-task.md), application source, database, model, controller, host image, 60,000 growth tokens and 45 minutes fixed. Upgrade the application and exporter dependencies together. Only package versions change in the starter example. Keep the MCP server and its composite telemetry topic at [5e7d3fc2](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-5e7d3fc2). Verify the pinned dispatch and server before inference. No query hints, mandated tools or retries.

Assess the executed path separately for per-SKU demand, stock lookup and missing rows, ticket total and all-SKU coverage. Full adoption requires both groupings and the coverage check in the typed relation. Record partial adoption, unsuccessful attempts and example receipt separately. Freeze before grading. Compare ranked, exclusion, retained cancellation, offline and submitted checks, growth tokens, tool use and elapsed time. One session per SDK cannot isolate a causal effect.

## Audit

Reproduce the comparison from the repository root without starting another session.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-sums-report /tmp/ranked-sums.json
cmp /tmp/ranked-sums.json "$d/evidence/growth-11/report.json"
```
