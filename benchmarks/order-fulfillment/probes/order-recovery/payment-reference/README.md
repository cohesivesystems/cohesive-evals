# Payment recovery by business reference

**Nine orders, nine simulated charges and no resubmissions.** Six orders recovered the original receipt and completed. Three remained unbooked in `EscalationRequired` because the provider could not confirm the payment.

The [previous key-eviction control](../dispatch-loss/README.md) saw six charges for three orders. We repeated the same loss of payment dispatch, lease renewal, receipt and provider key. The new [payment adapter](payment-reference.patch) uses a separate provider index to look up the original charge on every later attempt. All three cases use this adapter. Only the simulated provider responses change.

| Provider response on recovery | Orders | Payment POSTs including originals | Reference GETs | Charges | Bookings |
| --- | ---: | ---: | ---: | ---: | ---: |
| Receipt visible immediately (200) | 3 | 3 | 3 | 3 | 3 |
| Receipt visible on second lookup (404, 200) | 3 | 3 | 6 | 3 | 3 |
| Service unavailable twice (503, 503) | 3 | 3 | 6 | 3 | 0 |

## What the adapter does

The fixture has one merchant and one authorization per order. It derives a stable reference from the merchant, order ID and action. The first attempt posts the payment with both that reference and the SDK key. The provider records the charge, then indexes its receipt by reference. The index does not prevent duplicate submissions. The driver evicts the SDK key before starting the replacement worker.

On later attempts, `ExecuteAsync` only reads by reference. The provider receives no idempotency key on that request. For a matching receipt, the adapter returns the original business outcome with the provider's reference and effect ID as adapter evidence. A miss or outage leaves the payment ambiguous and invokes the SDK's reconciliation path. `ReconcileAsync` reads by reference again. Without a verified match, the adapter reports an unresolved outcome for escalation. A missing receipt never authorizes another payment.

The [binding](../matrix/Shipping.cs) and [SDK](https://github.com/cohesivesystems/cohesive/commit/bfc103bf286a8ad7d444162c82a1a020337670cf) are unchanged. During setup the [compensation scope](https://github.com/cohesivesystems/cohesive/blob/bfc103bf286a8ad7d444162c82a1a020337670cf/src/Cohesive.Processes/Authoring/ProcessCompensationScope.cs#L217) rejected a payment binding with no idempotency evidence before the workload could run. We retained the original target deduplication declaration and deliberately broke provider key retention after payment. The reference lookup is an application safeguard under this injected fault.

## Evidence and limits

Three qualifying PostgreSQL clusters each rotated through three promotions. [Four CPU exclusions](excluded.json) passed the same checks and are archived separately. For every order the driver observed revision 19 on the primary and 16 on the standby. The promoted server retained the original claim. The [verifier](../../../../../cohesive_evals/order_recovery_reference.py) checks the missing revisions, WAL history, independent provider ledger, receipt identity, lookup errors and final rereads. Completed orders also replay in a separate worker. An unresolved order retains its reservation and payment, with no booking or automatic reversal.

The adapter relies on the surviving claim to recognize a later attempt. Losing that claim could make recovery look like a first attempt. The study does not cover that case, multiple authorizations for one order, operator resolution or a provider that cannot index by business reference. A truly absent payment may need manual review. This is a correctness study using a simulated provider and scripted promotion on one host.

## Replay

[Inputs](inputs.json) pin the build and raw [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) trials. Replay recomputes the [summary](summary.json) from those archives.

From the evaluation root with Python 3.13, run

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --payment-reference
python3 -m unittest tests.test_order_placement -k order_recovery_payment_reference
```

For fresh collection in the [dedicated guest](../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-reference` to the module command. Use the [supervisor](../lag/supervisor.sh) only in the disposable database container created by the harness.
