# Transactional capture admission

A post-session replay of the [frozen MCP submission](../cohesive-mcp/submission.patch) using [transactional creation](https://github.com/cohesivesystems/cohesive/pull/801), [service registration](https://github.com/cohesivesystems/cohesive/pull/805) and [service composition](https://github.com/cohesivesystems/cohesive/pull/810). Both author grades stay unchanged.

## What the app declares

- [Capture and refund](cohesive-mcp.patch#L127) use two short PostgreSQL processes. Both lock the order first. Capture accepts an existing settlement, including a refunded one, before considering creation. Missing orders return 404 and unmet prerequisites return 409.
- For a new settlement, capture reads the authorization and passes it to a `CreatesFrom` transition. The new capture and refund keys have distinct prefixes on the authorization’s unique provider key. Existing settlements retain their original keys and receipts.
- [Both commands](cohesive-mcp.patch#L234) share the same write grant and response mapping. The HTTP 202 follows commit. [Delivery](cohesive-mcp.patch#L268) contacts the processor outside admission. The processor still needs to retain and deduplicate requests.
- The app retains schema setup, column conventions and the earlier payment authorization store. `PaymentSettlementStore` and its admission SQL are gone. The stable parent lock serializes admissions for one order. The underlying insert alone would report a duplicate as a conflict.

## Service composition

The [previous replay](https://github.com/cohesivesystems/cohesive-evals/blob/8423a72f52d9644568a13dfe4019f13f2d173880/cross-layer/order-fulfillment/full-stack/driver/evidence/settlement-06/transactional-creation/cohesive-mcp.patch#L201) created two one-operation services and mapped the status GET separately. [SettlementApi](cohesive-mcp.patch#L234) now declares one service.

```csharp
.Subjects<PaymentAdmission>(new("fulfillment.write"), TimeSpan.FromSeconds(5), r => r
    .Accepted(PaymentAdmission.Accepted)
    .Conflict(PaymentAdmission.Conflict)
    .NotFound(PaymentAdmission.UnknownOrder))
.Post("capture", "/orders/{id}/capture", new CaptureAdmission(domain))
.Post("refund", "/orders/{id}/refund", new RefundAdmission(domain))
.Get("status", "/orders/{id}/settlement", domain.PaymentSettlements,
    new("fulfillment.read"), SettlementView.From)
.Build();
```

[SettlementApplication](cohesive-mcp.patch#L201) shares one domain and mapping set with the existing backend. [SettlementStorage](cohesive-mcp.patch#L216) places orders, authorizations and settlements together. The SDK checks placement before startup and gives each command its own database transaction. GET checks the read grant and partition before lookup and authorizes the resource before calling the view projection.

The restricted identities below exercise grant denial (403). A separate [SDK PostgreSQL test](https://github.com/cohesivesystems/cohesive/blob/7820d22d414121034b0b290cb964818234720118/src/Cohesive.Tests/Postgres/ServiceSubjectRegistrationTests.cs#L187) checks that a caller admitted to the operation sees the same empty 404 for a missing or inaccessible row.

The [host](cohesive-mcp.patch#L255) still supplies the database, identity policy, processor client and delivery settings. Delivery uses the same mappings outside the transaction. The added model declarations make placement explicit and remove the persistence callback and separate status route.

## Verification

[Rebuild and qualify](../../../../settlement/README.md#transactional-capture-replay) with the [release and tree hashes](release.json). Each schedule starts from a fresh checkpoint. The upgrade cases switch from the submitted build on `8ffeb203` to the replay on `7820d22d` with the same rows and provider ledger.

[Retained checks](retained/) include 3,452 lifecycle comparisons and payment authorization and decline. Both submitted test commands passed with the [paired-index adjustment](../cohesive-mcp/read-diagnostic.json) from the original investigation. The HTTP test used the restored search index by dropping the empty-index override. The test files were unchanged.

| Check | Observed |
| --- | --- |
| [Standard](results/grade.json) and [pending](results/pending.json) | 16 and 20 racing commands, two and three crashes. Each run committed one capture and one refund. |
| [Lost capture reply](results/upgrade-capture.attempts.json) | Capture lookups rose from 1 to 3. One capture POST and one refund POST across both builds. |
| [Lost refund reply](results/upgrade-refund.attempts.json) | Refund lookups rose from 1 to 4. Neither POST was repeated during recovery. |
| [Seed 192](results/wire.json) | 64 replays and four restarts. Four captures and two refunds. |
| [Read-only caller](results/read-only.json) | Capture and refund returned 403 for both authorized and unknown orders. |
| [Write-only caller](results/write-only.json) | Status returned 403 for both orders. |
| [Disabled refund delivery](results/without-refund.json) | The intentional defect failed `commit-refunds` after a successful capture. |

The verifier requires a fresh lookup on replacement. The exact lookup counts can vary with timing. These observations cover the tested crash schedules and do not establish exactly-once transport.
