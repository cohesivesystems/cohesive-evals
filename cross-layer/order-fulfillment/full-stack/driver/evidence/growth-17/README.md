# Ranked picking with aggregate projections after a grouped filter

## Precommitted protocol

Compare one fresh Cohesive MCP session with [#178](../growth-16/). Use the [joint SDK and MCP release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-bfed4d41) from [Cohesive #663](https://github.com/cohesivesystems/cohesive/pull/663). Keep the [neutral task](../growth-08/ranked-task.md), database and application checkpoint apart from package pins and locks, model, controller, image, exporter source, tool schemas, guidance and example fixed. Stop at 60,000 growth tokens or 45 minutes. One attempt with no implementation hints or retries.

Record whether the author independently projects an aggregate after a grouped filter, which checks run in PostgreSQL, lookup use, setup errors, growth and time. Verify the frozen patch on independent restores with the ranked, exclusion, retained cancellation, offline and submitted checks. Inspect the executed PostgreSQL plan. One pair cannot establish a cost effect.

Before authoring, apply the source portion of [#178's patch](../growth-16/ranked/cohesive-mcp/submission.patch) and [this change](control.patch) to separate copies of each starter. The [control](control.json) distinguishes SDK support from the author's choice. It tests setup on both releases, ranked behavior on the new release and the exported model with the new MCP package. The [package check](package-check.json) compares shared DLLs in MCP and the corresponding SDK packages. The [lookup check](lookup-probe.json) tests source and dependency edits. These controls stay outside the author workspace and budget.
