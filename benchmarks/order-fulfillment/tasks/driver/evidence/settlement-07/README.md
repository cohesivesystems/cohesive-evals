# Settlement discovery on the integrated SDK

**Both authors used mapped transitions for refund admission and both receipts. Neither adopted the new transactional processes, service bindings or hosted delivery.** In [#245](../settlement-06/README.md) only the MCP arm registered SDK delivery. Its [store-free prototype](../settlement-06/transactional-creation/README.md) was a maintainer replay after the sessions. Neither new author saw it.

| Responsibility | [CLI only](cohesive/submission.patch) | [CLI + MCP](cohesive-mcp/submission.patch) |
| --- | --- | --- |
| Settlement model | [Separate domain](cohesive/submission.patch#L115) | [Added to FulfillmentDomain](cohesive-mcp/submission.patch#L82) |
| Capture | [SQL insert from authorization](cohesive/submission.patch#L277), creates the refund key later | [SQL insert](cohesive-mcp/submission.patch#L261) reserves both keys up front |
| Refund and receipts | [Mapped transitions](cohesive/submission.patch#L235) in a [local transaction](cohesive/submission.patch#L309) | [Mapped transitions](cohesive-mcp/submission.patch#L217) in a [local transaction](cohesive-mcp/submission.patch#L294) |
| Delivery | [SQL polling](cohesive/submission.patch#L339) with [BindIdempotentJson](cohesive/submission.patch#L403) for lookup and submission | [SQL polling](cohesive-mcp/submission.patch#L331) with [explicit HttpClient requests](cohesive-mcp/submission.patch#L435) |
| HTTP and status | [Minimal API routes](cohesive/submission.patch#L194) and a store query | [Minimal API routes](cohesive-mcp/submission.patch#L178) and a store query |

Both kept `PaymentSettlementStore`. Neither wired `CreatesFrom` to a capture process, `Storage.Postgres` to a service, or `Subjects` to the command and read endpoints. The [task](../../../settlement/task.md) leaves implementation open. It does not ask for new grants.

## What the traces show

Lines refer to the decompressed JSONL.

- [CLI](cohesive/events.jsonl.gz) opened the capability index at 5, delivery and provider guidance at 11, and PostgreSQL transactions at 19. It inspected the integrations package, then wrote the store at 26 and worker at 29.
- [MCP](cohesive-mcp/events.jsonl.gz) read the guide and workspace at 6–7 and opened the same three topics at 9, 13 and 17. It compared snapshots. A check with a raw transition ID failed at 40. It resolved and inspected the entity at 60 and 64 and successfully called check with the entity ID at 85.
- Both saw `CreatesFrom` in the inherited reservation code (CLI 9, MCP 10). Neither searched for that symbol or attempted a settlement creation transition. Both saw `RequestEffect` and `DeliverFrom` in the delivery guide. Neither tried registering them. The traces do not establish why.

## Discovery check outside the sessions

With the same packaged CLI and starter lockfile, `cohesive find "atomic commands"` returned no topic. Both `"transactional entity creation"` and `"protected entity reads"` returned `entity-delivery` and `http-api`. Exact lookup found `CreatesFrom`, `Subjects` and `ServiceSubjectBuilder`. The transaction guide shows the lower-level `PrepareTransition` and `InTransactionAsync` path both authors used.

That suggests testing a guide which connects those goals to a complete service on an unrelated domain. Delivery has a different problem. Both authors already found its guide.

## Qualification

Both authors finished within the [budget](PROTOCOL.md). Both passed two crashes, three crashes with 20 racing requests and four pending retries, 64 seeded wire replays, retained payment and 3,452 lifecycle observations. Each crash schedule recorded one POST per operation. That observation does not establish exactly-once transport. Removing only refund selection in the [CLI](cohesive/control/without-refund-delivery.patch) and [MCP](cohesive-mcp/control/without-refund-delivery.patch) controls preserved capture, eliminated refund traffic and failed at `commit-refunds`.

Both authors used Assurance transitions in generated property checks ([CLI](cohesive/submission.patch#L518), [MCP](cohesive-mcp/submission.patch#L520)). Both executables passed. The [MCP HTTP suite](cohesive-mcp/submitted-tests.json) passed. The [CLI HTTP suite](cohesive/submitted-tests.json) failed its comparison of existing reads after restart. The original grade stays failed.

The CLI instructions select a separate search index while retaining the database’s publication records. [Diagnostic restores](cohesive/read-diagnostic.json) exposed a weak assertion. With [logging only](cohesive/observe-reads.patch), three runs passed comparing **zero items with zero** for location A. Removing the index override gave **50 before and 50 after**. The initial failure did not identify which read changed, so its cause remains unconfirmed. The [independent check](../../../settlement/verify_settlement.py#L47-L54) compares the API against the restored documents for A, B and H.

[Protocol](PROTOCOL.md) · [Evidence summary](report.json) · [Reproduction](../../../settlement/README.md#integrated-settlement-discovery)

The [integrated release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-integrated-settlement-d31e91ea) changed the SDK, analyzer, lookup manifests, CLI and MCP server together. The #245 task, historical guide, application source, stores, model and per-arm tool inventory stayed fixed. Both dispatches were pinned before inference. A single pair cannot establish a regression or isolate the effect of MCP.
