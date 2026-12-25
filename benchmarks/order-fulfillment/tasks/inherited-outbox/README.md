# Add reviews to an existing warehouse outbox

This branch forks at the entry to step 6. All three arms inherit running PostgreSQL and Elasticsearch stores and an index worker that already consumes committed picking-line events. The product request, ordered-page oracle, search and review outages, retry semantics and budget come from the original reassignment task. Only the starting delivery infrastructure changes.

Before the sessions, each warehouse was restored twice. A rolled-back move published zero events. A committed move published one before/after event, the index recorded one receipt, and both affected pages matched the independent oracle. The unrelated H document remained at version 1. The author starts from the clean archive taken before these checks.

Use the existing reassignment verifier for behavioral comparisons. Freeze each session before revealing its result. Use the same model, 100,000 reported tokens including cached inputs, and a 45-minute ceiling. The code-only and MCP arms have the same SDK, source and offline development libraries. Only the third author can call semantic MCP tools. The evaluator keeps its assertions and fault controls outside the workspace.

[Issue #138](https://github.com/cohesivesystems/cohesive-evals/issues/138) · [Author request](task.md) · [Deployed feed](starting-contract.md) · [Independent checks](../reassignment/verify_moves.py)

The frozen Cohesive workspaces matched on application source and dependencies. Four generated NuGet files under `obj/` had different hashes, so the full workspaces were not byte-identical. The original manifests are preserved. Future restores put build intermediates outside the participant directory.

## Results

| Arm | Tokens at first over-budget report | Frozen authored result | Development reference |
|---|---:|---|---|
| Conventional | 118,586 | Empty patch, review route returned 404 | Passed |
| Cohesive | 120,588 | Empty patch, review route returned 404 | Passed |
| Cohesive + MCP | 112,780 | Empty patch, review route returned 404 | Passed |

All three sessions exhausted the budget during exploration. Cached input counts toward this budget. The code-only arm's first grading attempt hit an Elasticsearch startup deadline. Regrading the same frozen bytes on a fresh cluster yielded the reported HTTP assertion. The benchmark has no evidence of a relative authoring advantage on this task.

The development references share the deployed event producer. Both implementations project changed parent pairs from the retained outbox and acknowledge a batch of up to 64 together with its review effects. Replay clears only the review subscriber's receipts. Conventional reads the ordered review items with Npgsql, and Cohesive reuses the typed relation for that read. The application adds zero source-table triggers.

All three references passed independent pauses, recovery and repeated delivery. A forced PostgreSQL failure at commit left one item pending while search converged. Restart and replay produced one stable review. A seeded sequence of 16 real-store actions produced five reviews for five committed moves, preserved H at version 1, and matched the complete A and B pages. Both native arms also ran the retained Cohesive Assurance and Simulation model over 120 reachable states and 1,200 edges, plus 64 deterministic schedules of 32 steps. It detected the control that incorrectly collapsed two distinct moves with the same parents.

The two-store grader and the abstract finite model exercise different boundaries. The SQL writer is serial for the ordering check. The deployment retains events for the full pilot.

[Consumer SQL](reviews.sql) · [Shuffled delivery checks](fuzz_delivery.py) · [Commit fault](../reassignment/commit_fault.py) · [Next broker evolution](https://github.com/cohesivesystems/cohesive-evals/issues/140)

## Lean and Rust

The [maintainer qualification](lean-rust/SUBMISSION.md) reuses the deployed
SQL producer and index subscriber, runs the same warehouse grader and
checks independent review and archive replay across 73 retained events.
It leaves the original authoring sessions unchanged.
