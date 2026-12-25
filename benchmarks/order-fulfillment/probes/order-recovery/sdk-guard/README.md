# Losing a payment claim and then the recovery worker

**All six replacement workers reconciled without submitting a payment.** Three recovered the original receipt and booked shipping. Three held genuinely unpaid orders for review. The unguarded key-eviction control charged all three orders twice even though they completed successfully.

The [earlier claim-loss study](../claim-loss/README.md) put the recovery instruction in the adapter. This study uses [Cohesive #1284](https://github.com/cohesivesystems/cohesive/pull/1284) at [483707a7](https://github.com/cohesivesystems/cohesive/commit/483707a7d289423c4c8f4ab392f11dfc2d586376). Only the worker that dies receives the host instruction. Every replacement runs the same ordinary configuration. Calling the payment adapter's execution method always submits a POST. Only reconciliation performs a lookup.

| Situation at promotion | Orders | Worker kills during lookup | Payment POSTs including originals | Reference GETs | Simulated charges | Bookings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Paid, key retained, no guard | 3 | 0 | 6 | 0 | 3 | 3 |
| Paid, key evicted, no guard | 3 | 0 | 6 | 0 | 6 | 3 |
| Paid, key evicted, SDK guard | 3 | 3 | 3 | 6 | 3 | 3 |
| Never submitted, SDK guard | 3 | 3 | 0 | 6 | 0 | 0 |

## What survived

The [driver](sdk-guard.patch) ran three rotations on independent PostgreSQL clusters. Each rotation killed four primaries and promoted four physical standbys. All three runs met the existing isolation and physical CPU thresholds. The simulated payment ledger survived separately.

1. The standby stopped receiving WAL before the first payment claim. Every promotion restored revision 14 with zero payment attempts. The lost primary had either recorded the receipt at revision 19 or stopped before submission at revision 15.
2. In the two guarded cases the host acquired the next worker lease and called [RequireInitialReconciliationAsync](https://github.com/cohesivesystems/cohesive/blob/483707a7d289423c4c8f4ab392f11dfc2d586376/src/Cohesive.Storage/Processes/ProcessDurableRuntime.Operations.cs#L18-L65) for the pending payment. The SDK recorded a closed recovery attempt with ambiguous history and no dispatch at revision 16. Entering reconciliation renewed the worker lease at 17.
3. After the provider returned the original receipt or a 404, the worker killed itself with SIGKILL before returning the observation to the SDK. The driver observed exit 137 and reread the promoted database. It still held the requirement with zero recorded lookups and no receipt.
4. After lease expiry an ordinary worker acquired fence 3 and repeated the reference GET. The SDK recorded one observation from the two physical lookups. A receipt led to completion. A 404 left the payment at `EscalationRequired` because a missing result can be temporary. The driver reread every order after the last promotion.

The [verifier](../../../../../cohesive_evals/order_recovery_claim.py) checks the WAL gap, worker identities, lease fences, lookup responses, stored evidence, charge IDs, bookings and terminal replay against the independent provider ledger. The archive must reproduce the duplicate effects in the negative control.

## Limits

The host must fence the old writer, keep the affected identities outside the database and hold ordinary workers until the marker is confirmed. A second rollback could lose the marker. This study covers a second **worker** failure after confirmation. The order identity, business reference and provider ledger survived. Key eviction deliberately broke the provider's deduplication promise. These are correctness results for a simulated provider with scripted promotion on one physical host. They do not establish exactly-once delivery or measure throughput.

## Evidence and replay

[Inputs](inputs.json) pin the SDK, assembly digests, overlays, supervisor and [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) trials. Replay recomputes the [summary](summary.json).

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --sdk-guard
python3 -m unittest tests.test_order_placement -k order_recovery_sdk_guard
```

For fresh collection in the [dedicated guest](../../order-placement/README.md), add `--sdk /path/to/cohesive --work /new/scratch/shipping-guard` to the module command. Run the supervisor only in the harness's disposable database container.
