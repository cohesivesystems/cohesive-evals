# Capture and refund results

[Post-session check of refunds retried during an outage](refund-replay/README.md)

All three [#192](https://github.com/cohesivesystems/cohesive-evals/issues/192) authors finished inside the limits. Only the MCP submission declared the two processor operations in Cohesive. All three wrote application-specific admission, storage and worker code.

| Frozen submission | Input growth | Output | Charged | Application diff |
|---|---:|---:|---:|---:|
| [Conventional](settlement/conventional/session/submission.patch) | 14,326 | 10,565 | 24,891 | +190 / −0 |
| [Cohesive](settlement/cohesive/session/submission.patch) | 16,856 | 10,959 | 27,815 | +284 / −0 |
| [Cohesive + MCP](settlement/cohesive-mcp/session/submission.patch) | 36,752 | 13,576 | 50,328 | +373 / −17 |

The application diff counts C# and SQL under `src/` from `git apply --numstat`, including the MCP arm's renamed 12-line handler. The MCP run used 22,513 more charged tokens than code-only. Positive input growth accounted for 19,896 of that difference. The trace includes tool responses, shell inspection and edits. The meter cannot isolate the cost of MCP from those other choices.

## What each app owns

- **Conventional** stores the refund key as soon as staff request a refund. A missing capture receipt takes priority in the worker. It looks up or submits the relevant key over HTTP and conditionally records the receipt. The worker limits concurrency to eight.
- **Cohesive** follows its inherited authorization implementation. It uses SQL to claim up to 16 due rows with `SKIP LOCKED`, sends requests with HttpClient and records each result conditionally. The new operation has no Cohesive request declaration.
- **Cohesive + MCP** opened the provider example and used two `BindIdempotentJson` bindings. Refund admission and receipt updates are typed transitions, exercised offline against generated inputs. The app still creates keys, stores the settlement, selects due work, dispatches up to 32 operations concurrently and projects the public status. These concurrency settings were not benchmarked.

The optional [PostgreSQL request adapter](https://github.com/cohesivesystems/cohesive/pull/667) was in both native feeds. Neither submission used it. The trace does not establish that the MCP author considered it. One limitation matters here. Staff can request a refund before the capture reference exists. A single immutable refund request cannot yet be constructed. Something durable must remember that intent, recover the capture and then bind the refund to its receipt. A useful next comparison is a typed process that coordinates both requests, with the same two crash points.

## Post-session replay

The [atomic refund replay](atomic-replay/README.md) uses the published SDK to bind the refund route to a generated process. It replaces hand-written transaction handling for this command. The worker and capture flow remain application code. All six checks matched the frozen MCP submission.

## Qualification

All three passed the double crash with a single linked capture and refund, 16 concurrent submissions, and the original three reviews intact. The separate wire check collected on four fresh orders, refunded two and repeated 64 commands across four restarts. Each submitted test suite passed. Reapplying the parent payment fault test to the final apps reproduced its original grade, and each offline lifecycle check matched 3,452 observations.

The same independent simulation ran on both native feeds. It explored 24 states and 192 edges, exercised 64 deterministic schedules of 32 steps, and detected a forgotten refund, a changed retry key and a premature refund. Those results describe the model. The process kills and external ledger checks exercise the applications.

## Scope

The [protocol](../../../settlement/README.md) starts from the original three [payment submissions](../integrations-01/README.md). The [provider replay](../provider-01/README.md) supplied packages only. Neither experimental application became a parent. The conventional and code-only parents already handled payment using handwritten HTTP. The MCP parent had existing typed reservation and local transition examples. Different starting code and one session per arm limit attribution.

[Recorded grades](report.json) · [Product request](../../../settlement/task.md) · [Independent verifier](../../../settlement/verify_settlement.py) · [Reconstruction and audit](../../../settlement/audit.py)
