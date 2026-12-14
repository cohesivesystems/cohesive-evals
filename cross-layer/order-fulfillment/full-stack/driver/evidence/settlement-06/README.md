# Did the authors find and use SDK delivery?

**The MCP author used SDK delivery for capture and refund. The CLI-only author implemented both directly.** Both saw the capability index. In [#243](../settlement-05/README.md) both built custom workers, even though the CLI-only author had opened the delivery example.

| Arm | #243 on `00c46d9c` | This pair on `8ffeb203` |
| --- | --- | --- |
| CLI only | Opened the example, used a custom worker with receipt transitions | Read the index, then used [SQL for admission and receipt writes](cohesive/submission.patch#L169-L287) and a [custom HTTP worker](cohesive/submission.patch#L293-L373). No settlement transitions. |
| CLI + MCP | Saw delivery names, pursued transactions, used a custom worker | Opened the example and looked up the APIs. Declared [both request effects](cohesive-mcp/submission.patch#L217-L222), [bound them](cohesive-mcp/submission.patch#L307-L323) and [registered the worker](cohesive-mcp/submission.patch#L447-L449). Capture admission still [uses SQL](cohesive-mcp/submission.patch#L358). Refund admission [applies a transition](cohesive-mcp/submission.patch#L380). |

## Discovery evidence

Line numbers refer to decompressed JSONL.

- [CLI trace](cohesive/events.jsonl.gz) line 5 returned the index. No command opened delivery guidance or queried those symbols.
- [MCP trace](cohesive-mcp/events.jsonl.gz) lines 5 and 7 returned the index and workspace. Lines 9–10 opened `provider-requests` and `entity-delivery`. Lines 25, 32 and 36 returned the signatures for `RequestEffect`, `DeliverFrom` and `PostgresDeliveryRoutes.Bind`. The author wrote the declaration and binding at lines 46 and 49.
- MCP checks by raw transition ID failed at lines 90–92. The entity check succeeded at 93. The author produced a final message at 118. The following meter update crossed the 60,000 limit by 155. The [controller](cohesive-mcp/session.json) recorded a budget stop. We graded the files at cutoff with no edits or extension. The [CLI session](cohesive/session.json) completed within budget.

## Did the new guard unlock this solution?

The [MCP model](cohesive-mcp/submission.patch#L198-L215) checks for an empty reference and validates the receipt separately. It never needed the new empty-or-same guard. After freezing, we ran the unchanged MCP application and test sources on #243’s SDK. The [three-crash check](prior-sdk/pending.json) passed with [one POST per operation](prior-sdk/pending.attempts.json). This single pair shows independent adoption. It cannot attribute that choice to the SDK change or MCP.

## Independent checks

Both passed two crashes, three crashes with four pending retries and 20 racing requests, 64 seeded replays, retained payment and 3,452 lifecycle observations. Each crash schedule recorded one capture POST and one refund POST. Removing only [refund selection](cohesive/control/without-refund-delivery.patch) or [the refund binding](cohesive-mcp/control/without-refund-delivery.patch) left one committed capture, no refund calls and the expected failure at `commit-refunds`. The MCP wire check and prior-SDK comparison each needed a new restore after Elasticsearch startup failed. Both passed sequentially with unchanged deadlines.

## Submitted tests

[CLI tests](cohesive/submitted-tests.json) passed. The [MCP verification project](cohesive-mcp/submitted-tests.json) passed, but its HTTP test failed [the protected-read assertion](cohesive-mcp/submission.patch#L751). The [command](cohesive-mcp/submission.patch#L72) gives the cloned database a new empty search index while retaining its publication checkpoints.

Two [diagnostic restores](cohesive-mcp/read-diagnostic.json) left the grade unchanged. [Logging differences](cohesive-mcp/observe-reads.patch) showed only `/locations/A/pick-list` changing from populated to empty. Running the unmodified test without that index override kept the restored database and index together and passed.

[Protocol](PROTOCOL.md) · [Report](report.json) · [Reproduction](../../../settlement/README.md#idempotent-receipt-discovery)

The task, guide, checkpoint, model, tool executables and limits match #243 within each arm. Updates cover the SDK, analyzer, locks and lookup manifests. The guide retains the original two package versions. Its example passed separately with the installed references. Before inference we restored missing host-only exporter dependencies and dropped an incompatible legacy lookup flag. The MCP session exposed the same ten tools as #243. The setup errors occurred before inference.

## Post-session prototype

[Transactional capture](transactional-creation/README.md) applies transactional entity creation and automatic service authorization to a copy of the MCP submission. The authored code and grades above remain frozen.
