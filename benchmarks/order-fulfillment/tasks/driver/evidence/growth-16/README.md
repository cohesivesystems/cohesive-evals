# Ranked picking with an aligned MCP expression catalog

**Both grouping levels and all eligibility checks ran in PostgreSQL.** The [typed query](ranked/cohesive-mcp/submission.patch#L122) summed each SKU's lines as long, left-joined stock by location and SKU, and treated missing rows as zero. Its second grouping required every SKU to have enough stock and the ticket total to equal the order remainder.

| [Observed](report.json) | [#175](../growth-14/) | Integrated MCP |
|---|---:|---:|
| Growth tokens | 40,292 | 41,733 |
| Positive input growth | 29,816 | 31,955 |
| Output tokens | 10,476 | 9,778 |
| Seconds | 268.9 | 278.4 |
| Shell commands | 23 | 28 |
| MCP calls | 21 | 17 |
| Lookup pages with hits | 7 | 8 |
| Empty pages | 1 | 1 |
| Stale lookup failures | 4 | 0 |
| Initial A rows returned to application | 208 lines | 104 eligible orders |

The [executed plan](ranked/cohesive-mcp/plan.json) shows two aggregates, including BOOL_AND. [#175](../growth-14/ranked/cohesive-mcp/plan.json) returned individual lines for application grouping. Both applications [sort and take 50](ranked/cohesive-mcp/submission.patch#L97) in .NET for ordinal ID ties. The reader's outer limit permits over two billion rows. This workload does not demonstrate an early stop or a latency improvement.

## What changed during authoring

- The [trace](ranked/cohesive-mcp/events.jsonl.gz) shows four lookups with pending application edits at events 35, 37, 38 and 51. Three returned signatures. RelationQueryAssurance returned an empty page. No lookup failed. The author found ReadTables at event 14 but kept [three individual mappings](ranked/cohesive-mcp/submission.patch#L71).
- The author used an explicit long conversion inside Sum and implicit widening for the stock comparison. The [separate control](../growth-15/cast-check.json) also exercised the exact explicit stock cast that failed in #175. Both forms passed all 15 ranked checks.
- Event 27 exposed another limitation. Projecting a new Sum after a grouped Where failed because only group keys were available. The author joined the order first, put Sum and All in the predicate, then projected keys. Events 42 and 49 recorded failed attempts to use default collation for ordinal equality. The final mapping uses C.
- Growth rose by 1,441 tokens (3.6%). Input growth rose by 2,139 and output fell by 698. The meter rose from 23,510 at event 39 to 28,536 at event 62 across the collation experiments, SQL inspection and tool calls. These are cumulative readings, not a cost estimate for any one API.

## Qualification and reproducibility

The reconstructed submission passed 15 ranked checks over 120 orders, seven exclusions, 310 retained cancellation checks, 3,452 offline comparisons and the [author's tests](ranked/cohesive-mcp/submitted-tests.json). The [frozen query](ranked/cohesive-mcp/semantic-validation.json) passed MCP validation. A separate PostgreSQL restore with auto_explain reproduced the primary grade.

The [first run](../growth-15/) used 44,908 tokens with an older validator. We retained it separately because its MCP server misdiagnosed widening. The [packaged control](semantic-check.json) confirms six diagnostics before and zero after aligning the catalog. The integrated pair uses [SDK 66d73a36](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-66d73a36) and [MCP d896d98c](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-d896d98c). These are individual development observations. They cannot isolate the effects of the changes.

Reproduce both session reports and the comparison from the repository root.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-widening-report /tmp/ranked-widening.json
cmp /tmp/ranked-widening.json "$d/evidence/growth-16/report.json"
```

## Precommitted protocol

Compare one new author session with [#175](../growth-14/), following the [same protocol](../growth-15/#precommitted-protocol). The first [development session](../growth-15/) remains frozen and reported separately. Its MCP binary came from the lookup branch and lacked the SDK's new expression catalog. At event 64 it flagged a working query as invalid. The integrated [MCP package](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-d896d98c) builds both changes together. No PR was merged into main.

Only the server changes relative to that first session. Keep the SDK, author dispatch, neutral task, 60,000 growth tokens and 45 minutes fixed. One session per server, with no selection by score. The [semantic check](semantic-check.json) runs both packaged validators against the same exported explicit-cast control before authoring. The [lookup probe](lookup-probe.json) repeats the application edit and lock drift checks. Neither control enters the author workspace or budget.
