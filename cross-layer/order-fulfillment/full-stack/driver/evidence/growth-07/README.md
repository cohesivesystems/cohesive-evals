# Ranked picking with a grouped telemetry example

The MCP author requested the expanded example and used a typed join between covered tickets and fulfillment orders. In [#162](../growth-06/README.md), its typed relation only filtered and projected eligible orders produced by a view. In this run, the relation also checks local partition, packed status, positive remaining quantity, sufficient release allowance, and equality between ticket quantity and remaining units.

| Condition | #162 growth | This run | Change | Input growth | Output | Seconds |
|---|---:|---:|---:|---:|---:|---:|
| Conventional | 17,076 | 19,687 | +2,611 | 13,594 | 6,093 | 152 |
| Cohesive | 21,197 | 21,853 | +656 | 15,759 | 6,094 | 147 |
| Cohesive + MCP | 36,695 | 35,562 | −1,133 | 26,842 | 8,720 | 230 |

| Responsibility | Conventional | Cohesive | Cohesive + MCP |
|---|---|---|---|
| Join assignments to ticket lines, total repeated lines by order/SKU | Inline SQL | SQL view | SQL view |
| Left-join stock, treat missing stock as zero, require coverage across every SKU, total units per order | Inline SQL | SQL view | SQL view |
| Join to the order and check lifecycle, allowance and remaining units | Inline SQL | SQL view | Typed relation |
| Select the requested location and read typed rows | Npgsql | Npgsql | Typed parameter, projection and Cohesive reader |
| Sort by priority and ordinal ID, take 50 | .NET | .NET | .NET |

The MCP submission’s view is a narrower contract: it returns the quantity of a stock-covered warehouse ticket. Its Cohesive relation owns whether the fulfillment order is ready. The example demonstrated both groupings, a left join and an all-members predicate; the submitted relation delegated those operations to its view. Retrieval and full adoption are measured separately. [MCP patch](ranked/cohesive-mcp/submission.patch) · [Cohesive patch](ranked/cohesive/submission.patch) · [conventional patch](ranked/conventional/submission.patch)

The expanded answer was 4,037 characters, up from 2,545. The MCP turn made nine semantic calls including the successful lookup. Its growth charge fell by 192 input-growth and 941 output tokens. Both control charges rose. One fresh turn per arm provides a comparison of the observed submissions; the change in average cost or likelihood of adoption remains unknown.

All three frozen submissions reconstructed exactly and passed 15 ranked checks over 120 orders, 310 retained cancellation observations, 3,452 offline comparisons and their own submitted tests. [Audited grades and model usage](report.json)

## Reproduction

The [preregistered inputs](inputs.json) at `1875eaa` reference the [#162 comparison](../growth-06/README.md) and the exact three dispatch hashes. The tool-only [MCP prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-189ddd1b) embeds the same telemetry program and writer DDL exercised by the integration test. Admission extracted both blocks from the published stdio response and ran them against disposable PostgreSQL using the frozen application packages. The [launch audit](launch.json) verified all 53 mounted server files and matched the prior container options.

To run fresh turns, follow [#162's procedure](../growth-06/README.md#run-and-replay) with tag `eval-mcp-189ddd1b` for the host-side tool. Keep the original ranked packet, SDK, application image, exporter and nine-tool inventory. Use each submission’s recorded migration and submitted-test commands on clean restores when regrading. The [wording guidance for new tasks](../../../../TASK-GRAPH.md#writing-new-task-packets) is outside the author workspace.

To verify all three traces, grades and comparison totals without inference, run from the repository root:

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-grouped-report /tmp/ranked-grouped.json
cmp /tmp/ranked-grouped.json "$d/evidence/growth-07/report.json"
```
