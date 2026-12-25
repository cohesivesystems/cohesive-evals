# Refund delivery after the receipt guard upgrade

**Both authors saw the delivery capability. Only the CLI-only author opened the delivery guide. Both built their own workers.** The generated application code uses Cohesive transitions for admission and recording receipts. SQL selects pending work. Each worker looks up a retained result before submitting by key.

| Arm | [#236](../settlement-04/README.md) | Fresh session on [00c46d9c](https://github.com/cohesivesystems/cohesive/pull/773) |
| --- | --- | --- |
| CLI only | Listed the guide filename. Custom worker. | [Trace](cohesive/events.jsonl.gz) line 5 returned the entire index. Line 12 returned the `entity-delivery` example. The author wrote [selection SQL](cohesive/submission.patch#L266-L282) and a [hosted HTTP worker](cohesive/submission.patch#L322-L404). |
| CLI + MCP | Read the index and consulted the transaction guide. Custom worker. | [Trace](cohesive-mcp/events.jsonl.gz) line 6 returned the index. MCP named `RequestEffect` and `DeliverFrom` at line 14. Line 21 opened the transaction guide. Lines 53 and 81 inspected the settlement entity. No delivery-specific lookup. The author wrote [selection SQL](cohesive-mcp/submission.patch#L342-L359) and a [hosted HTTP worker](cohesive-mcp/submission.patch#L400-L488). |

## Could the submitted transitions register?

Neither author tried. After freezing, we ran [one probe](compatibility/Program.cs) against both unmodified applications in disposable test projects. This checks registration only.

- **CLI only** [registered both effects](compatibility/cohesive.txt). Its [refund guard](cohesive/submission.patch#L89-L94) checks three state prerequisites and a nonempty receipt. It passes the stored capture reference as the refund input.
- **CLI + MCP** [failed registration for both effects](compatibility/cohesive-mcp.txt). The [transitions](cohesive-mcp/submission.patch#L151-L170) accept either an empty stored reference or a repeat of the same receipt. For example, `settlement.RefundReference == "" || settlement.RefundReference == receipt.Reference`. This mixes state and input inside a disjunction. The authoring SDK (`00c46d9c`) rejected that form.

The [earlier replay](../settlement-04/sdk-delivery/README.md) demonstrated a direct comparison between the stored capture and the source on the refund receipt. Neither fresh model used that comparison. The traces cannot establish why either author chose its worker.

**After freezing**, [the same probe and a separate SDK worker replay](sdk-delivery/README.md) succeeded on both models with `8ffeb203`. The original observations and grades still describe the authored workers.

## Qualification

Each frozen submission passed two crashes, three crashes with four pending retries and 20 racing requests, 64 seeded replays with four restarts, 3,452 offline lifecycle observations, the earlier payment check and its submitted checks. Each crash schedule recorded one capture POST and one refund POST per arm.

In disposable copies, we removed only refund selection from the [CLI query](cohesive/control/without-refund-delivery.patch) and the [MCP query](cohesive-mcp/control/without-refund-delivery.patch). Both controls failed at `commit-refunds` with one confirmed capture and no refund traffic. This ties delivery to the submitted queries.

**Excluded setup error.** The initial CLI-only submitted HTTP run restored the older CLI fixture (`af51f7634`). Its different order IDs returned 404. The earlier payment migration also failed on that lineage. The archived checks restore the same MCP settlement (`2c4c52336`) and payment (`a66004651`) inputs for both arms. Neither author session nor the independent crash grades used the wrong fixture.

## What stayed fixed

[Protocol](PROTOCOL.md) · [Report](report.json) · [Reproduction](../../../settlement/README.md#receipt-guard-discovery-repeat)

We changed the SDK, analyzer, dependent lockfiles and lookup manifests. Both arms used the same payment application and data, task, guide, model, controller, executable tools and 60,000 growth / 45-minute budget as their counterparts in #236. The [guide](../settlement-04/COHESIVE-EXAMPLE.md) still shows two historical test package versions. The existing projects already reference the new versions. The example passed separately with those versions substituted outside the authors’ workspaces. The MCP exporter used the same source with the new SDK lock.

These are two fresh development sessions. They show what each author found and used once. They cannot establish an SDK or MCP effect.
