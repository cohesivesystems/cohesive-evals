# Did authors discover incremental service registration?

**Neither author opened the new example or bound a service.** Both used a settlement store, conditional SQL for capture, explicit ASP.NET routes and a hosted worker they wrote themselves. Both worked from the same [payment starter and task](PROTOCOL.md).

| Arm | [#256](../settlement-08/README.md) | This run |
| --- | --- | --- |
| CLI | SQL admission and receipts, custom worker | [SQL store](cohesive/submission.patch#L133), [direct routes](cohesive/submission.patch#L104), [HTTP worker](cohesive/submission.patch#L287) |
| CLI + MCP | Mapped refund transition and SDK delivery with `RequestEffect` and `DeliverFrom` | [Prepared refund and receipt transitions](cohesive-mcp/submission.patch#L150), [direct routes](cohesive-mcp/submission.patch#L94), [typed requests in a custom worker](cohesive-mcp/submission.patch#L298) |

The MCP author used `BindIdempotentJson` and `ExecuteAsync`. The application polls for due rows, runs requests in parallel, schedules retries and writes receipts. In #256 the SDK worker owned those steps. One run per arm cannot explain this difference.

## What reached the authors

- [CLI trace](cohesive/events.jsonl.gz) line 5 returned the frozen guide. It predates `atomic-service`. Line 18 wrote the store. No discovery topic was opened.
- [MCP trace](cohesive-mcp/events.jsonl.gz) lines 11–13 opened provider requests, entity delivery and the workspace. The last two mentioned `atomic-service`. The author looked up `BindIdempotentJson` at 17, opened `transition-admission` at 23 and wrote the store at 29. The transition guide contained no pointer to the service example. The workspace mentioned it under durable execution. The [#256 MCP author](../settlement-08/README.md#discovery-sequence) opened the full example via CLI.
- The new registration code never appeared in either trace. These sessions test whether authors find the example unaided. They cannot establish how helpful it is after opening it.

| Growth tokens charged | #256 | This run | Stop |
| --- | ---: | ---: | --- |
| [CLI](cohesive/session.json) | 27,861 | 32,874 | Completed |
| [CLI + MCP](cohesive-mcp/session.json) | 61,628 | 64,684 | First usage update over 60,000 |

The overrun is the size of the last reported increment beyond the limit. The MCP submission was frozen before updating `SUBMISSION.md`. We used the inherited migration and the test commands recorded in the trace. No extra author turn was granted.

## Separate SDK control

We upgraded copies of [#256’s admission replay](../settlement-08/admission/README.md) to [the published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-ownership-a84bf476). The old mixed-field control built and migrated, then [failed at binding](binding/rejected.json) before listening. It named `capture`, `example/order` and the missing logical owner `Partition`. Previously the request reached a 403. The aligned copy [passed three crashes](binding/aligned.json) with [one POST per operation](binding/aligned.attempts.json). Neither copy was part of either author's workspace.

## Qualification

[Both arms](report.json) passed the two- and three-crash schedules, pending retries, 64 seeded wire replays, retained payment checks and 3,452 lifecycle observations per arm. Each crash schedule recorded one POST for capture and one for refund. Disabling only refund selection in each copy caused `commit-refunds` with one capture and no refund traffic.

The [CLI tests](cohesive/submitted-tests.json) passed. The [MCP tests](cohesive-mcp/submitted-tests.json) passed the build and generated checks, then failed the [protected-read assertion](cohesive-mcp/submission.patch#L696) both in the author session and on a fresh restore.

We added [logging only](cohesive-mcp/observe-reads.patch) to a separate copy. The [diagnostic runs](cohesive-mcp/read-diagnostic.json) isolated a fixture problem. The submitted HTTP command points at a different warehouse index while keeping the restored publication state.

| Index | Pick-list counts at successive reads | Outcome |
| --- | --- | --- |
| Submitted override, full setup | 50 → 0 | Only `/locations/A/pick-list` changed |
| Submitted override, HTTP check after build | 0 → 0 → 0 | Empty comparisons passed |
| Restored index, HTTP check after build | 50 → 50 → 50 | Passed |

The inherited endpoint can switch from the database to an index without a page for this location. The [independent checks](../../../settlement/verify_settlement.py#L48) use the restored index and compare its documents with the HTTP response. The original failed test stays in the grade.

[Reproduction](../../../settlement/README.md#incremental-adoption-and-ownership-validation) · [Pre-session protocol](PROTOCOL.md) · [SDK PR #819](https://github.com/cohesivesystems/cohesive/pull/819)
