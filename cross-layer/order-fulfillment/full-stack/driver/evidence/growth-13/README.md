# Ranked picking with scoped read mappings and SDK lookup

Both sessions used [two typed groupings](ranked/cohesive-mcp/submission.patch#L135) and computed eligibility in PostgreSQL. The fresh author used [separate identity and column declarations](ranked/cohesive-mcp/submission.patch#L96) for both key shapes. That pattern failed at startup in [#173](../growth-12/). The fresh application built and served its first pick request without a mapping correction.

The author still wrote three table names and six column overrides. At [trace](ranked/cohesive-mcp/events.jsonl.gz) event 28, an exact search for `ReadTable` returned two overloads on `PostgresPersistenceBindings`. Neither mentioned the scoped `ReadTables` shortcut. The author never queried it. The guide and example stayed unchanged.

| [Session results](report.json) | #173 | Fresh MCP | Change |
|---|---:|---:|---:|
| Growth tokens | 49,572 | 44,791 | −4,781 (−9.6%) |
| Positive input growth | 38,804 | 35,706 | −3,098 |
| Output tokens | 10,768 | 9,085 | −1,683 |
| Shell commands | 26 | 20 | −6 |
| MCP calls | 9 | 26 | +17 |
| Elapsed seconds | 288.0 | 241.9 | −46.1 |

Of 18 lookup calls, eight returned signatures, two found no matches and eight failed. Events 17–20 and 22–25 requested 18 or 15 results against a maximum of 10. The remaining calls requested 10. The tool should advertise its bounds and link related methods. Shell commands inspecting package files fell from nine (events 15, 17, 19, 21, 24, 30, 48, 74 and 77) to three (46, 50 and 56), all for testing APIs in the new session. Counts include mixed commands.

The meter stood at 23,474 when the first application edit completed (event 34), down from 32,206 (event 28 in #173). After that point the fresh session used 21,317 versus 17,366. These are cumulative readings around shell calls that also built the application. One session per version cannot attribute savings to lookup or mapping changes.

## Qualification

Both sessions passed 15 ranked checks over 120 orders, seven exclusions, 310 retained cancellation checks, 3,452 offline comparisons and their own suites. The [submitted tests](ranked/cohesive-mcp/submitted-tests.json) included 64 generated cases and a live restart check.

The frozen patch reconstructed the submitted source from the checkpoint. The [executed plan](ranked/cohesive-mcp/plan.json) came from a separate PostgreSQL restore with JSON `auto_explain` that reproduced the primary grade. The query sums repeated SKU lines, treats missing stock as zero and checks the ticket total and every SKU with a second aggregate including `BOOL_AND`. Both sessions returned 104 eligible orders for the initial A page. [The application](ranked/cohesive-mcp/submission.patch#L80) sorts by priority and ordinal ID and takes 50. The database limit guards against reader overflow.

Before the first model turn, the controller rejected the tenth tool. We updated its inventory check to require the exact [pinned list](pins.json) and started one author session. There was no previous turn or transcript.

## Reproduction

From the repository root, audit the frozen dispatch, tool results, usage, grades and prior reports without running another session.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-mappings-report /tmp/ranked-mappings.json
cmp /tmp/ranked-mappings.json "$d/evidence/growth-13/report.json"
```

## Precommitted protocol

Compare one fresh MCP session to [#173](../growth-12/) with the same [neutral task](../growth-08/ranked-task.md), starting application and database, model, controller, image, 60,000 growth tokens and 45-minute ceiling. Upgrade the application and exporter to [16d62e36](https://github.com/cohesivesystems/cohesive/pull/658) and the server to [2a0c5a3b](https://github.com/cohesivesystems/cohesive/pull/659). Leave workspace guidance, tool descriptions for existing tools, the default guide text and runnable PostgreSQL example unchanged. No required implementation, extra hints, prior solutions or retries.

Record tool exposure separately from successful lookup, and schema mapping choices separately from typed aggregation. Inspect both grouping levels, coverage, missing stock, reader, host-side ordering and the executed plan. Compare package searches, mapping failures, growth and elapsed time. The [preflight](lookup-probe.json) runs outside the session and is excluded from author usage. Freeze before grading. Rebuild and run the ranked, exclusion, retained cancellation, offline and submitted checks. One session per version with multiple simultaneous changes cannot isolate any one change's effect.
