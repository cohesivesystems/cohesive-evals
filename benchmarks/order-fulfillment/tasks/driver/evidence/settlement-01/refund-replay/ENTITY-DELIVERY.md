# Deliver from the settlement entity

The [application change](entity-delivery.patch) replaces the [97-line worker](DISPATCH.md) with 31 lines. The application still defines the two processor requests and the transitions that record their receipts. It binds each request to a stored key and an input. Refund delivery additionally requires a refund request and a confirmed capture.

```csharp
routes.Request(processor.Refund.BindIdempotentJson(client, "refunds", "refunds/by-key"),
    key: s => s.RefundKey, input: s => new(s.CaptureReference),
    record: domain.SettlementTransitions.RecordRefund,
    receipt: s => s.RefundReference, reference: r => r.Reference,
    enabled: s => s.RefundRequested, prerequisite: s => s.CaptureReference);
```

[The SDK](https://github.com/cohesivesystems/cohesive/pull/720) claims up to 32 due rows per pass, skips locked rows, releases the connection before HTTP and checks the claim token under lock before applying the receipt transition. A superseded worker discards its reply. The one-second retry interval can delay a refund after capture. Overlapping requests still require provider deduplication and stable inputs.

The existing admission Process, schema, capture creation SQL and status endpoint stay in place. This is a maintainer replay on the frozen Cohesive + MCP submission. It measures recovery behavior and leaves the original scores unchanged.

The [next replay](EFFECTS.md) moves the declarations into the model and derives eligibility from transition guards.

## Recovery checks

Each [upgrade](entity-delivery.json) uses the same PostgreSQL database and independent processor ledger across three host kills. The predecessor admits the capture and the pending refund. The grader swaps binaries after the processor commits either operation but before the application learns the receipt. Four of the 20 submissions in concurrent groups arrive while the refund reply is unavailable.

| Starting worker on `40ce9a2d` | Lost capture reply | Lost refund reply |
| --- | --- | --- |
| Store-based worker from [atomic admission](../atomic-replay/README.md) | One capture, one refund | One capture, one refund |
| SQL worker from [dispatch](DISPATCH.md) | One capture, one refund | One capture, one refund |

The [control](entity-delivery-control.json) selects the wrong stored key for refunds in the replacement. The processor accepts a second refund for the same capture. The independent ledger catches it.

The new application also matched the two-crash run, 64 seeded HTTP replays, the third-crash pending check, prior payment recovery, 3,452 offline observations, submitted tests and all five authorization cases. The separate bounded simulation detected all three model defects.

## Reproduce

After [preparing the replay](README.md#reproduce), run `python3.13 "$d/refund_replay.py" "$trial" --target entity`. The driver restores each predecessor separately at both lost replies.
