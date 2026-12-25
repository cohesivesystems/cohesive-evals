# Ranked picking with aggregate projections after a grouped filter

**The new projection works. The fresh author chose a different join order and needed only group keys.**

In [#178](../growth-16/), the first design grouped rows by order, filtered for complete stock coverage and projected a total to join against the order. That failed at setup. The [unscored control](control.patch) restored that design on copies of #178's application source.

```csharp
var tickets = stockChecks.GroupBy(row => new { row.OrderId, row.Priority })
    .Where(group => group.All(row => row.Covered))
    .Select(group => new PickingTicket(group.Key.OrderId, group.Key.Priority, group.Sum(row => row.Quantity)));
```

The [control](control.json) reproduced the old setup error. The new SDK passed all 15 ranked checks on 120 orders, and the bundled MCP validator returned zero diagnostics. All 11 [shared assemblies](package-check.json) matched byte for byte.

## Fresh session

The [fresh author](ranked/cohesive-mcp/submission.patch#L143) joined orders before computing SKU demand. That brought the remaining quantity into the grouping key. The author could check the total directly in the predicate and return just the two fields required by the endpoint.

```csharp
.GroupBy(row => new { row.OrderId, row.Priority, row.Remaining })
.Where(group => group.All(row => row.Covered) && group.Sum(row => row.Quantity) == group.Key.Remaining)
.Select(group => new PickListEntry(group.Key.OrderId, group.Key.Priority));
```

[#178's final query](../growth-16/ranked/cohesive-mcp/submission.patch#L122) joined orders after stock coverage but before the second grouping. Both used three individual table mappings, a composite stock key, zero for missing stock, two database aggregates and [ordinal sorting and Take(50) in .NET](ranked/cohesive-mcp/submission.patch#L119). Both executed plans returned 104 eligible orders for the initial location A page. The [new plan](ranked/cohesive-mcp/plan.json) came from an independent restore with PostgreSQL auto_explain that reproduced the ranked grade. Neither plan stopped at 50.

| [Observed](report.json) | [#178](../growth-16/report.json) | Fresh MCP |
|---|---:|---:|
| Growth tokens | 41,733 | 36,964 |
| Positive input growth | 31,955 | 28,666 |
| Output tokens | 9,778 | 8,298 |
| Seconds | 278.4 | 230.9 |
| Shell commands | 28 | 18 |
| MCP calls | 17 | 10 |
| Lookup pages with hits | 8 | 3 |
| Empty pages | 1 | 1 |
| Stale lookup failures | 0 | 0 |

Growth fell by 4,769 tokens (11.4%). The fresh [trace](ranked/cohesive-mcp/events.jsonl.gz) shows a working endpoint at event 27. The [previous session](../growth-16/ranked/cohesive-mcp/events.jsonl.gz) hit the grouped projection error at event 27 and investigated collation and generated SQL at events 42–61. Both encountered the pg_dump 16 versus PostgreSQL 17 mismatch and used a template copy instead. The fresh author made all four SDK lookups before editing. There is no evidence that the new projection caused the token or time difference.

## Qualification

The frozen submission passed 15 ranked checks over 120 orders, seven exclusions, 310 retained cancellation checks, 3,452 offline comparisons and the [submitted tests](ranked/cohesive-mcp/submitted-tests.json). The [reconstructed query](ranked/cohesive-mcp/semantic-validation.json) passed the released MCP validator. The control and fresh grades are separate.

Rebuild the comparison from the repository root without running another author session.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-projection-report /tmp/ranked-projection.json
cmp /tmp/ranked-projection.json "$d/evidence/growth-17/report.json"
```

## Precommitted protocol

Compare one fresh Cohesive MCP session with [#178](../growth-16/). Use the [joint SDK and MCP release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-bfed4d41) from [Cohesive #663](https://github.com/cohesivesystems/cohesive/pull/663). Keep the [neutral task](../growth-08/ranked-task.md), database and application checkpoint apart from package pins and locks, model, controller, image, exporter source, tool schemas, guidance and example fixed. Stop at 60,000 growth tokens or 45 minutes. One attempt with no implementation hints or retries.

Record whether the author independently projects an aggregate after a grouped filter, which checks run in PostgreSQL, lookup use, setup errors, growth and time. Verify the frozen patch on independent restores with the ranked, exclusion, retained cancellation, offline and submitted checks. Inspect the executed PostgreSQL plan. One pair cannot establish a cost effect.

Before authoring, apply the source portion of [#178's patch](../growth-16/ranked/cohesive-mcp/submission.patch) and [this change](control.patch) to separate copies of each starter. The [control](control.json) distinguishes SDK support from the author's choice. It tests setup on both releases, ranked behavior on the new release and the exported model with the new MCP package. The [package check](package-check.json) compares shared DLLs in MCP and the corresponding SDK packages. The [lookup check](lookup-probe.json) tests source and dependency edits. These controls stay outside the author workspace and budget.
