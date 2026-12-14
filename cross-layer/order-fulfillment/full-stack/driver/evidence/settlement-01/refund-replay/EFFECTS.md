# Portable settlement requests

The [change](effects.patch) moves the capture and refund declarations into the processor model. The host binds them to PostgreSQL and HTTP. It deletes the separate worker file. Compared with the [first entity worker](ENTITY-DELIVERY.md), the net change is **two additional application lines**. The benefit here is that the transition supplies the eligibility checks and we can inspect those checks offline.

```csharp
RefundEffect = domain.PaymentSettlements.RequestEffect(Refund,
    key: s => s.RefundKey, input: s => new(s.CaptureReference),
    record: domain.SettlementTransitions.RecordRefund,
    receipt: s => s.RefundReference, reference: r => r.Reference,
    outstanding: s => s.RefundRequested);
```

The flag records an obligation. The merchant can owe a refund before receiving the capture reference. The state guard on `RecordRefund` requires a confirmed capture and an empty refund reference. The [SDK](https://github.com/cohesivesystems/cohesive/pull/720) uses these conditions to select work. The transition runs in full with the actual reply under the row lock. This version relies on stable keys, inputs and intent. The [next replay](RECOVERY.md) pins the outstanding key at claim time. Revocation would need separate tracking and reconciliation.

## Evidence

- [Offline table](Effects.cs) checks both requests on five legal settlement states, then exercises valid and empty replies through Transition Assurance. Removing the capture prerequisite only from `RecordRefund` causes the waiting state to fail the independent eligibility check.
- [Live upgrades](effects.json) replace each of three earlier workers after a lost capture reply and after a lost refund reply. Every run retains one capture and one refund across three crashes and 20 submissions. The [wrong-key control](effects-control.json) issues a second refund and fails `recovered-retry-ledger`.
- Original settlement, 64 seeded HTTP replays, pending retries, payment recovery, 3,452 lifecycle observations, authorization and bounded simulation matched. An early setup registered the worker with the endpoints and required a provider in the authorization-only host. Moving registration to the application host restored all five cases with the original fixture.

The exit codes in [the original evidence](effects.json) list the offline suite first and settlement integration second. The submitted offline tests passed on all three restores. The submitted integration test missed its five-second deadline for the refund commit after restart on the first run (line 172). It passed on both fresh reruns with the same deadline and binaries. The cause remains undetermined. The independent grades and [all three submitted test results](effects.json) are reported separately.

This maintainer replay leaves the submissions and scores frozen. The offline table exercises the actual declarations. The separate simulation checks a bounded model. The ledger supplies independent evidence of provider effects.

## Reproduce

After [preparing the replay](README.md#reproduce), run `python3.13 "$d/refund_replay.py" "$trial" --target effects`. The driver restores each predecessor separately at both lost replies.
