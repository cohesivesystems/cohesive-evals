# Ranked picking with integer widening and package-scoped SDK lookup

**Development run with an older MCP expression catalog.** [Use the aligned release comparison here](../growth-16/). This session used SDK 66d73a36 and server 1899e089. We kept it because the integration issue affected the author.

The first typed query ran, including the explicit long stock cast. [Event 64](ranked/cohesive-mcp/events.jsonl.gz) then showed six diagnostics from the MCP validator for a function already supported by the runtime. Two comparisons failed. The author changed the mapped stock units to long and moved the ticket balance check to the application. An attempt to project an aggregate after a grouped filter also failed at event 79. The final [query](ranked/cohesive-mcp/submission.patch#L186) projects both aggregates before filtering. It passed the semantic check at event 97.

The [plan](ranked/cohesive-mcp/plan.json) returned 104 stock-covered tickets. The [application](ranked/cohesive-mcp/submission.patch#L160) compared each ticket total with the remaining quantity, sorted and took 50. All independent and submitted suites passed. [Usage](report.json) was 44,908 growth tokens (32,548 input growth and 12,360 output) in 307.8 seconds. All 12 lookup calls completed. The five after the initial edits followed a workspace refresh.

## Precommitted protocol

Compare one fresh Cohesive MCP session against [#175](../growth-14/). Upgrade the [SDK](https://github.com/cohesivesystems/cohesive/pull/662) and [MCP server](https://github.com/cohesivesystems/cohesive/pull/661). Keep the [neutral task](../growth-08/ranked-task.md), application and exporter source apart from package pins and locks, database checkpoint, gpt-6.2-sol, controller, container image, MCP tool schemas, workspace guidance and PostgreSQL example fixed. Allow 60,000 growth tokens and 45 minutes, whichever comes first. No extra hints or retries.

Record successful, empty and stale lookups, edits visible to lookup, mapping choice, grouping and stock checks, sorting, executed plan cardinality, growth and elapsed time. Freeze and reconstruct the patch before ranked, exclusion, retained cancellation, offline and submitted checks. Capture the executed plan on a separate restore. One pair with two changes cannot identify separate effects.

Two unscored controls stay outside the session. [Lookup](lookup-probe.json) compares the two packaged servers on the same upgraded starter after a source edit and probes lockfile drift on the new server. [Widening](cast-check.json) checks the original and explicit long stock conditionals from [the prior diagnostic](../growth-14/cast-check.json) on separate restores with the new SDK.
