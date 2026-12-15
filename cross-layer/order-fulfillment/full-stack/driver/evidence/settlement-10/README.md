# Did contextual guidance lead to service composition?

**Both authors received working examples. Neither registered a service.** Both wrote `PaymentSettlementStore`, admitted capture with SQL and mapped their own ASP.NET endpoints. Their use of the SDK changed lower in the stack.

| Arm | [#258](../settlement-09/README.md) | This run |
| --- | --- | --- |
| CLI | SQL admission and receipts, custom HTTP delivery | [Mapped refund and receipt transitions](cohesive/submission.patch#L214) in local transactions. [Handwritten HTTP delivery](cohesive/submission.patch#L361) |
| CLI + MCP | Mapped refund and receipts, typed HTTP requests in a custom delivery loop | [Mapped refund](cohesive-mcp/submission.patch#L347), [two request effects](cohesive-mcp/submission.patch#L118) and [SDK delivery](cohesive-mcp/submission.patch#L382). The [host loop](cohesive-mcp/submission.patch#L406) calls `RunOnceAsync` and handles idle delay and database errors |

The [CLI routes](cohesive/submission.patch#L165) and [MCP routes](cohesive-mcp/submission.patch#L228) both call the store directly. Neither submission used a Process for capture, `BindAtomic` for commands or a service projection for the GET.

## What appeared before the store was written

- [CLI trace](cohesive/events.jsonl.gz) line 10 opened `postgres-transactions` and `provider-requests`. The response included both the existing-host registration and the library's `CardApi` declaration. The store appeared at line 18. The #258 CLI author opened no guide topic.
- [MCP trace](cohesive-mcp/events.jsonl.gz) line 6 returned the workspace service entry. Lines 11–12 showed registration through `postgres-transactions` and `entity-delivery`. Lookups for `DeliverFrom`, `BindIdempotentJson` and `RequestEffect` linked to `atomic-service` at 16, 18 and 22. The store and delivery bindings appeared at 34. The full declaration in `provider-requests` arrived at 99, after those edits.

Neither author opened the standalone `atomic-service` topic or example. Returned text establishes exposure only. The traces cannot tell us why the authors kept direct routes.

## Controls and budget

We pinned the [protocol](PROTOCOL.md) and both dispatches before inference. Only the [discovery tools](https://github.com/cohesivesystems/cohesive/releases/tag/eval-service-context-c15ad4ae) changed. The application SDK remained on [a84bf476](../settlement-09/sdk.json). The guide, task, starter, model, checkpoint and 45-minute ceiling matched #258.

| Growth tokens charged | #258 | This run | Stop |
| --- | ---: | ---: | --- |
| [CLI](cohesive/session.json) | 32,874 | 41,328 | Completed |
| [CLI + MCP](cohesive-mcp/session.json) | 64,684 | 60,177 | First usage update over 60,000 |

The budget charges positive input growth plus output. Both MCP runs reached the same limit. The difference in their final increments says little about efficiency. One session per arm cannot establish that guidance caused the implementation changes.
## Qualification

Both submissions were frozen and reconstructed before grading. The [audit](report.json) checks the dispatch pins and results. Each arm passed both crash schedules, including four pending retries during the three-crash run, 64 wire replays over four restarts, retained payment and 3,452 lifecycle comparisons. The [CLI](cohesive/submitted-tests.json) and [MCP](cohesive-mcp/submitted-tests.json) build, offline and HTTP commands passed. The #258 MCP HTTP test failed on its warehouse check. The new tests are independently authored, so this does not establish a fix for that earlier failure.

For each arm, the processor logged one capture POST and one refund POST in each crash schedule. This is an observation under those schedules. It does not guarantee exactly-once transport.

We disabled refund delivery in separate copies by changing the [CLI selection query](cohesive/control/without-refund-delivery.patch) or removing the [MCP route binding](cohesive-mcp/control/without-refund-delivery.patch). Both controls failed at `commit-refunds` with one capture and no refund requests.

[Reproduce the run](../../../settlement/README.md#contextual-service-discovery) · [SDK PR #822](https://github.com/cohesivesystems/cohesive/pull/822)
