# Losing the first payment claim

**The first attempt after promotion can be a second real payment.** In every case, the promoted server showed the payment as `Pending` with zero attempts. Cohesive assigned ordinal 1 to the next invocation. The provider had already charged nine of twelve orders.

| Provider and recovery policy | Orders | Payment POSTs, including originals | Lookup GETs | Simulated charges | Bookings |
| --- | ---: | ---: | ---: | ---: | ---: |
| Paid, key retained, use attempt number | 3 | 6 | 0 | 3 | 3 |
| Paid, key evicted, use attempt number | 3 | 6 | 0 | 6 | 3 |
| Paid, key evicted, host requires lookup | 3 | 3 | 3 | 3 | 3 |
| Never submitted, host requires lookup | 3 | 0 | 6 | 0 | 0 |

The first two groups resubmitted with the same SDK key each order had used originally. Only the provider that still remembered the key returned the original charge. With an explicit instruction from the recovery host, the adapter queried the separate business reference instead. All three previously paid orders in that group recovered the original receipt. The three genuinely unpaid orders escalated after two 404s. This conservative policy held legitimate work for review. The [delayed lookup experiment](../payment-reference/README.md) shows why a 404 alone cannot settle the question.

## How the test separates these cases

The [probe](claim-loss.patch) disconnects physical replication immediately before the first payment claim. Three fresh clusters each undergo four primary failures and promotions. The driver rotates the order of the cases across trials. [Three additional runs](excluded.json) exceeded the physical CPU limits and passed the same checks separately. The standby stays at revision 14. In the paid cases, the original worker records the claim, renews it, dispatches the payment and saves the receipt at revision 19. In the unpaid control it stops at revision 15, after the claim but before the provider call.

The driver reads both servers before killing the primary. After promotion, the guarded paid and unpaid cases receive the same host instruction. It conveys uncertainty about the restored state, without revealing whether a charge exists. The payment reference uses the merchant, order and action. The simulated provider can still find an earlier charge by that reference after it forgets the SDK key.

The [verifier](../../../../../cohesive_evals/order_recovery_claim.py) checks the disconnected WAL stream, every missing revision, adapter invocations, provider requests, key reuse and charge IDs. It compares both the original and final receipts with the independent ledger and rereads every order on the last primary. Replaying the archive must reproduce the duplicate charges in the eviction control.

## SDK assessment

**Keep provider lookup in the adapter. A reusable SDK safeguard would be an opt-in way for the host to require reconciliation before dispatch.** The experiment exercised this with an adapter option. No SDK change is needed to use that approach today.

- The [claim implementation](https://github.com/cohesivesystems/cohesive/blob/bfc103bf286a8ad7d444162c82a1a020337670cf/src/Cohesive/Execution/DurableOperationReferenceExecutor.cs#L1159-L1174) derives the next ordinal from persisted attempts. After history loss, it cannot tell whether the old worker contacted the provider. The [reconciliation API](https://github.com/cohesivesystems/cohesive/blob/bfc103bf286a8ad7d444162c82a1a020337670cf/src/Cohesive/Execution/DurableOperationReferenceExecutor.cs#L1597-L1627) requires an existing attempt and a reconciliation requirement. A pending request has neither.
- The host or failover controller knows which work may have lost history. It should fence the old writer and retain that scope outside the database being restored. All replacement workers must honor it, including after another restart. The probe passes the instruction to a dedicated worker after confirming primary death. It does not implement a production failover controller.
- The adapter knows the reference, receipt format and whether the provider can prove absence. A match should retain the provider's evidence. An uncertain answer should block dispatch and lead to review. Sending a new payment would require an authoritative negative result and protection against a concurrent submission.
- If multiple integrations need this policy, the SDK could require the explicit host instruction to be honored before invoking a side effect, record the decision durably and block if the adapter cannot reconcile. Keep the normal first-attempt path unchanged. The unpaid control demonstrates the cost of treating every first attempt as uncertain. It needed review even though no payment had been made.

The relevant claim, reconciliation and durable runtime code was unchanged between [the tested SDK](https://github.com/cohesivesystems/cohesive/commit/bfc103bf286a8ad7d444162c82a1a020337670cf) and [main at review](https://github.com/cohesivesystems/cohesive/commit/e24162c201de9e14255396d290865f122dfba364). Only the pinned revision was executed.

## Limits and replay

The operation identity survived. The adapter binding still declares target deduplication, and key eviction deliberately violates that assumption. The provider ledger and single host survived. This tests neither complete loss of the order nor competing primaries, real payments or automatic routing.

[Inputs](inputs.json) pin the build, supervisor and [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) trials. Replay recomputes the [summary](summary.json).

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --claim-loss
python3 -m unittest tests.test_order_placement -k order_recovery_claim_loss
```

For fresh collection in the [dedicated guest](../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-claim-loss` to the module command. Only run the supervisor in the disposable database container created by the harness.
