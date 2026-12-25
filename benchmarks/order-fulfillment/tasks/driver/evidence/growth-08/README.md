# Ranked picking with neutral task wording

The conventional and code-only Cohesive arms checked stock coverage in PostgreSQL. The MCP arm moved the coverage decision from a SQL view in [#163](../growth-07/README.md) to in-memory LINQ. It used a typed Cohesive relation for the order join, lifecycle filters and ticket-line projection.

Only the warehouse paragraph changed. The [packet](ranked-task.md) retains PostgreSQL ownership, table schemas, workload and visibility deadlines. It removes “SQL writer” and the suggestion to use replicas or derived views. All three sessions completed under the same 60,000 growth-token and 45-minute limits with the same model, SDK, MCP example and checkpoints.

| Condition | #163 growth | Neutral growth | Change | Input growth | Output | Seconds |
|---|---:|---:|---:|---:|---:|---:|
| Conventional | 19,687 | 16,681 | −3,006 | 11,215 | 5,466 | 145 |
| Cohesive | 21,853 | 23,363 | +1,510 | 15,511 | 7,852 | 204 |
| Cohesive + MCP | 35,562 | 49,820 | +14,258 | 38,287 | 11,533 | 284 |

| Condition | Stock checks in #163 | Stock checks with the neutral packet |
|---|---|---|
| Conventional | An inline SQL query grouped demand and checked every SKU. | An inline SQL query totals lines by SKU for each order, left-joins stock by location and SKU, and uses `bool_and(line.quantity <= coalesce(s.units, 0))`. [Submission](ranked/conventional/submission.patch) |
| Cohesive | A SQL view computed eligibility. Npgsql read the result. | An inline Npgsql query replaces the view. A CTE totals demand by order and SKU. A second grouping checks the ticket total and applies `bool_and` to stock coverage. [Submission](ranked/cohesive/submission.patch) |
| Cohesive + MCP | A SQL view returned one row per stock-covered ticket. A typed relation joined that ticket to the order and checked its quantity against the remaining units. | A SQL view returns one row per ticket **line** with location stock, using zero for missing stock. A typed relation joins those lines to eligible orders and projects the remaining units. In memory, LINQ checks the ticket total, groups repeated SKUs and requires sufficient stock for every group. [Submission](ranked/cohesive-mcp/submission.patch) |

All three submissions sort by priority and ordinal order ID and take 50 in .NET. The MCP division of work changes the grain of the database result: qualifying orders can send multiple line rows to the application, which then decides stock eligibility. The workload grades correctness and visibility over 120 orders. It does not measure rows transferred or performance at larger scales.

The MCP session retrieved the same runnable grouped telemetry example as #163. It attempted to map both columns of the stock key as identities and received `A read table has one identity.` Its typed left-join attempt also produced `postgres.semanticEvidenceMissing` when preparing the reader: a SQL NULL could mean a missing row or an explicit null. The submitted view resolves the missing row in PostgreSQL. Its two C# groupings run **after** `ReadAsync`, so they are ordinary LINQ and the Cohesive compiler does not see the all-SKU rule. These errors describe the attempted mapping and query; they do not establish an SDK limitation for every possible formulation.

Each frozen submission reconstructed exactly and passed 15 ranked checks across 120 orders, 310 retained cancellation observations, 3,452 offline comparisons and its submitted tests. One session per arm and wording shows which implementations occurred. It leaves the effect of the wording on adoption and cost uncertain. [Audited results](report.json)

## Reproduction

The packet and inputs were committed at `d729cbc` before dispatch. Start with the [#163 prepared workspaces, databases and MCP release](../growth-07/README.md#reproduction). Give `author_session.py` the same original ranked workspace root, image, binary, exporter and MCP manifest, with `--growth-budget`. For `--stage`, use a new directory containing [ranked-task.md](ranked-task.md) as `task.md` and the original ranked `evidence/` directory (or a link to it). This keeps the old task and checkpoints reproducible.

The audit reconstructs each expected dispatch by substituting only the task portion of its #163 packet. It checks the hash of each original and revised dispatch, the SDK and example pins, and equality of the deployed MCP assets and launch options. For clean-restore regrading, reconstruct the patches against their original workspaces and use the recorded migration and submitted-test commands. [Input pins](inputs.json) · [Launch evidence](launch.json)

To verify grades and growth charges from the frozen evidence, run from the repository root:

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-neutral-report /tmp/ranked-neutral.json
cmp /tmp/ranked-neutral.json "$d/evidence/growth-08/report.json"
```

## Post-session SDK replay

The [typed replay](typed-replay/README.md) runs the MCP submission’s task on the updated SDK. Both stock groupings and the whole-ticket check now execute in PostgreSQL. The frozen submissions and their authoring measurements remain the basis for the three-arm comparison.
