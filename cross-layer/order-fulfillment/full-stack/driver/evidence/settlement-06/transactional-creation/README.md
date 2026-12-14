# Transactional capture admission

A post-session replay of the [frozen MCP submission](../cohesive-mcp/submission.patch) on [Cohesive #801](https://github.com/cohesivesystems/cohesive/pull/801). Both author grades stay unchanged.

## What the app declares

- [Capture and refund](cohesive-mcp.patch#L88) use two short PostgreSQL processes. Both lock the order first. Capture accepts an existing settlement, including a refunded one, before considering creation. Missing orders return 404 and unmet prerequisites return 409.
- For a new settlement, capture reads the authorization and passes it to a `CreatesFrom` transition. The new capture and refund keys have distinct prefixes on the authorization’s unique provider key. Existing settlements retain their original keys and receipts.
- [Both commands](cohesive-mcp.patch#L208) share the same write grant and response mapping. The HTTP 202 follows commit. [Delivery](cohesive-mcp.patch#L256) contacts the processor outside admission. The processor still needs to retain and deduplicate requests.
- The app retains schema setup, column conventions and the earlier payment authorization store. `PaymentSettlementStore` and its admission SQL are gone. The stable parent lock serializes admissions for one order. The underlying insert alone would report a duplicate as a conflict.

## Verification

[Rebuild and qualify](../../../../settlement/README.md#transactional-capture-replay) with the [release and tree hashes](release.json). Each schedule starts from a fresh checkpoint. The upgrade cases switch from the submitted build on `8ffeb203` to the replay on `d24f14f0` with the same rows and provider ledger.

[Retained checks](retained/) include 3,452 lifecycle comparisons and payment authorization and decline. Both submitted test commands passed with the [paired-index adjustment](../cohesive-mcp/read-diagnostic.json) from the original investigation. The HTTP test used the restored search index by dropping the empty-index override. The test files were unchanged. Removing only `fulfillment.write` in a separate copy gave 403 on both commands for an authorized order and an unknown order.

| Check | Observed |
| --- | --- |
| [Standard](results/grade.json) and [pending](results/pending.json) | 16 and 20 racing commands, two and three crashes. Each run committed one capture and one refund. |
| [Lost capture reply](results/upgrade-capture.attempts.json) | Capture lookups rose from 1 to 3. One capture POST and one refund POST across both builds. |
| [Lost refund reply](results/upgrade-refund.attempts.json) | Refund lookups rose from 1 to 4. Neither POST was repeated during recovery. |
| [Seed 192](results/wire.json) | 64 replays and four restarts. Four captures and two refunds. |
| [Disabled refund delivery](results/without-refund.json) | The intentional defect failed `commit-refunds` after a successful capture. |

The verifier requires a fresh lookup on replacement. The exact lookup counts can vary with timing. These observations cover the tested crash schedules and do not establish exactly-once transport.
