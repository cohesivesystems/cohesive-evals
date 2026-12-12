# Ranked picking with an aligned MCP expression catalog

## Precommitted protocol

Compare one new author session with [#175](../growth-14/), following the [same protocol](../growth-15/#precommitted-protocol). The first [development session](../growth-15/) remains frozen and reported separately. Its MCP binary came from the lookup branch and lacked the SDK's new expression catalog. At event 64 it flagged a working query as invalid. The integrated [MCP package](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-d896d98c) builds both changes together. No PR was merged into main.

Only the server changes relative to that first session. Keep the SDK, author dispatch, neutral task, 60,000 growth tokens and 45 minutes fixed. One session per server, with no selection by score. The [semantic check](semantic-check.json) runs both packaged validators against the same exported explicit-cast control before authoring. The [lookup probe](lookup-probe.json) repeats the application edit and lock drift checks. Neither control enters the author workspace or budget.
