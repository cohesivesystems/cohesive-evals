# Ranked picking with a targeted MCP example

The MCP author requested `learn(topic: "external-postgres")` and received the complete published example. Its submission used a typed relation and reader for the endpoint. A PostgreSQL view still owned the joins, grouped SKU demand, stock coverage and lifecycle eligibility. [MCP patch](ranked/cohesive-mcp/submission.patch) · [Published tool](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-ef539ffe)

| Condition | #161 growth | This run | Change | Input growth | Output | Implemented query |
|---|---:|---:|---:|---:|---:|---|
| Conventional | 18,042 | 17,076 | −966 | 11,508 | 5,568 | Inline SQL, Npgsql reader |
| Cohesive | 26,061 | 21,197 | −4,864 | 14,164 | 7,033 | PostgreSQL view, Npgsql reader |
| Cohesive + MCP | 30,744 | 36,695 | +5,951 | 27,034 | 9,661 | PostgreSQL view, typed Cohesive reader |

In #161 the MCP author read its SQL view using a handwritten Npgsql command and row mapper. Here it declared a typed `ReadyPick` source, bound it with `ReadTable`, filtered it by a location parameter and projected a `PickListEntry`. All three submissions sorted eligible rows in .NET with ordinal ID comparison before taking 50. [Original comparison](../growth-05/README.md) · [Conventional patch](ranked/conventional/submission.patch) · [Cohesive patch](ranked/cohesive/submission.patch)

The MCP increase splits into 2,444 more input-growth tokens and 3,507 more output tokens. The topic content was 2,545 characters. After the lookup, the author made eight workspace calls including one failed call and two responses of 35,389 text characters each. Response lengths describe the traffic. The controller meters whole model requests and cannot assign a precise token cost to the lookup. With one turn per condition, this run establishes discovery and partial use, and leaves the effect on average cost open.

Each arm passed 15 ranked checks on 120 orders, 310 retained cancellation observations, 3,452 offline comparisons and its own submitted suite. All three frozen patches reconstructed exactly. [Audit report](report.json)

## Run and replay

The [inputs](inputs.json) were committed at `c702142` before dispatch. One concurrent turn per arm, gpt-6.2-sol, 60,000 growth tokens or 45 minutes. All three dispatches matched #161 byte for byte. The model, writable sources, offline package feed, application SDK, exporter and task were unchanged. A new host-only MCP server supplied the same nine tool names, with an optional topic on `learn`. The [launch check](launch.json) matched the container options and verified every mounted server file against the downloaded package. The example uses an external telemetry writer and contains no pick-list solution.

To reproduce a fresh run, prepare the [#161 ready tree](../growth-05/README.md#reproduce). Download `eval-mcp-ef539ffe` from the Cohesive releases and run `full-stack/mcp/mounts.py TOOL_DIR DOWNLOADED_FEED`. Use the #161 ranked launch command for each arm with the new `TOOL_DIR/host-only/cohesive-mcp.json` as its server manifest. Keep the #161 exporter and pass `--growth-budget`. Follow the same freeze and clean-restore grading instructions with each submission’s recorded migration and test commands.

Verify the report without a model call from the repository root:

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-lookup-report /tmp/ranked-lookup.json
cmp /tmp/ranked-lookup.json "$d/evidence/growth-06/report.json"
```
