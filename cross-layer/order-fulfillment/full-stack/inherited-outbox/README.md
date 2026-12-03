# Add reviews to an existing warehouse outbox

This branch forks at the entry to step 6. All three arms inherit running PostgreSQL and Elasticsearch stores and an index worker that already consumes committed picking-line events. The product request, ordered-page oracle, search and review outages, retry semantics and budget come from the original reassignment task. Only the starting delivery infrastructure changes.

Before the sessions, each warehouse was restored twice. A rolled-back move published zero events. A committed move published one before/after event, the index recorded one receipt, and both affected pages matched the independent oracle. The unrelated H document remained at version 1. The author starts from the clean archive taken before these checks.

Use the existing reassignment verifier for behavioral comparisons. Freeze each session before revealing its result. Use the same model, 100,000 reported tokens including cached inputs, and a 45-minute ceiling. The code-only and MCP arms have the same SDK, source and offline development libraries. Only the third author can call semantic MCP tools. The evaluator keeps its assertions and fault controls outside the workspace.

[Issue #138](https://github.com/cohesivesystems/cohesive-evals/issues/138) · [Author request](task.md) · [Deployed feed](starting-contract.md) · [Independent checks](../reassignment/verify_moves.py)
