# Did the runnable example lead to atomic service adoption?

**One author opened the example. Neither used its service pattern.** Both kept SQL capture admission, `PaymentSettlementStore` and explicit HTTP routes. The CLI + MCP submission adopted hosted delivery. The CLI-only submission implemented settlement with SQL and a custom worker.

| Arm | [#254](../settlement-07/README.md) | This repeat |
| --- | --- | --- |
| CLI | Mapped refund and receipt transitions. Custom worker using `BindIdempotentJson`. | [Conditional SQL writes](cohesive/submission.patch#L164) for both commands and receipts. [Custom worker](cohesive/submission.patch#L268) using `HttpClient`. |
| CLI + MCP | Mapped refund and receipt transitions. Custom worker using `HttpClient`. | [Mapped refund transition](cohesive-mcp/submission.patch#L306). [Request effects](cohesive-mcp/submission.patch#L56) for both operations with [bound routes](cohesive-mcp/submission.patch#L240) and a [hosted worker](cohesive-mcp/submission.patch#L362). |

## Discovery sequence

Lines refer to decompressed JSONL. The fixed participant guide predates `atomic-service`.

- [CLI](cohesive/events.jsonl.gz) read the printed index at 5 and opened `provider-requests` at 13. The new topic never appeared in the returned output. The author wrote [direct routes](cohesive/submission.patch#L102) and SQL at 21.
- [CLI + MCP](cohesive-mcp/events.jsonl.gz) opened the CLI delivery and transaction guides at 9. Both linked the topic. At 17, `cohesive learn atomic-service` returned the example including `CreatesFrom`, `Storage.Postgres` and `Subjects`. At 26 the author looked up `PrepareTransition` and `PostgresDeliveryRoutes`. At 31 it wrote the implementation, including [direct routes](cohesive-mcp/submission.patch#L181). Its first MCP call was `workspace` at 51. At 73–74 it checked and inspected the settlement entity.

The CLI provided the example before the MCP calls. There is no recorded attempt to compile an atomic service. The hosted worker uses an existing API which the [#245 MCP author](../settlement-06/README.md) also used. These observations cannot explain either choice or isolate an MCP effect. The task leaves architecture open.

[Post-session replay](admission/README.md) binds all three routes on the existing host. It also reproduces an ownership-field mismatch that returns 403 before the business rule runs.

## Qualification

Both passed two- and three-crash recovery, pending retries, 64 seeded wire replays, retained payment and 3,452 lifecycle observations per arm. Each crash schedule recorded one capture POST and one refund POST. Removing only [refund selection](cohesive/control/without-refund-delivery.patch) or [the refund binding](cohesive-mcp/control/without-refund-delivery.patch) left one capture, no refund traffic and a failure at `commit-refunds`.

[CLI](cohesive/session.json) completed at 27,861 charged tokens. [CLI + MCP](cohesive-mcp/session.json) stopped at the first update above 60,000 (61,628). We preserved the cutoff files. The author had added [Assurance property checks](cohesive-mcp/submission.patch#L416) and an [HTTP test](cohesive-mcp/submission.patch#L485), but had not updated `SUBMISSION.md`. We used the inherited `--migrate-only` command and ran the submitted test file explicitly.

Both [CLI](cohesive/submitted-tests.json) and [CLI + MCP](cohesive-mcp/submitted-tests.json) test runs passed. CLI added an HTTP suite and retained the existing property checks. Its suite requests a separate warehouse index. As [#254 showed](../settlement-07/cohesive/read-diagnostic.json), two empty reads can pass that comparison. The [independent verifier](../../../settlement/verify_settlement.py#L48) checks public results against restored documents.

[Protocol](PROTOCOL.md) · [Report](report.json) · [Reproduction](../../../settlement/README.md#runnable-atomic-service-discovery)

Only the [discovery binaries](https://github.com/cohesivesystems/cohesive/releases/tag/eval-atomic-service-d4e0ff8d) changed. Both arms retained #254’s application packages, analyzer, manifests, author image, task, guide, model, 45-minute limit and growth budget. Dispatches were pinned in `f8fe10f1` before inference. Both patches were frozen and verified against the original workspaces before grading.
