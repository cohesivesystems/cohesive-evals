# Lost payment dispatch during PostgreSQL failover

**The provider's key retention determined whether a retry charged twice.** When the promoted standby still knew that the payment had been dispatched, the replacement worker looked up the charge. When it retained only the earlier claim, the replacement worker sent the payment again with the same idempotency key.

Three qualifying native trials with no exclusions rotated the following cases through three successive promotions on each fresh cluster. Each case started with one successful simulated charge and a receipt saved on the old primary.

| State on the promoted server | Provider key | Recovery request | Payment submissions across 3 orders | Simulated charges |
| --- | --- | --- | ---: | ---: |
| Dispatched | Retained | GET | 3 | 3 |
| Claimed | Retained | POST | 6 | 3 |
| Claimed | Deliberately evicted | POST | 6 | 6 |

All nine orders reached `Completed`. **Three orders violated the single-charge requirement**, one per trial in the eviction control. Each still had a single reservation and booking. A green replay check means the archived observations are consistent, including the three duplicate charges.

## Why these cases differ

The [binding](../matrix/Shipping.cs) declares target deduplication and supports reconciliation. The [adapter](../matrix/Remote.cs) sends the SDK's idempotency key on both POST and GET. When the provider still recognized that key, it returned the original effect ID. The negative control deliberately removed only the payment key after promotion, leaving the original charge in place. That simulated a provider unable to honor deduplication across the recovery interval. No real payments were involved.

The simulated service logs the HTTP method, key, lookup result and effect ID independently of the process checkpoint. Its append-only list of applied effects survives each primary failure. The business receipt names the order and action, so two charges can produce the same receipt text. Counting receipts or completed orders alone would miss the duplicate.

## Method

The [overlay](dispatch-loss.patch) extends the [asynchronous lag workload](../lag/README.md) on unchanged [SDK bfc103bf](https://github.com/cohesivesystems/cohesive/commit/bfc103bf286a8ad7d444162c82a1a020337670cf). The standby catches up and then disconnects immediately before the selected commit. The receipt-only case promotes revision 18 in place of 19. In the other cases the standby stays at revision 16. The primary records dispatch at 17, renews the worker lease at 18 and records the receipt at 19. The intervening lease acquisition returned `Replayed` at revision 17. The verifier initially expected that acquisition to advance the revision. It now checks acquisition and renewal separately using the unchanged raw files.

The original worker exits after the local store returns `Applied`. The driver reads both servers before the [supervisor](../lag/supervisor.sh) kills the primary and promotes the disconnected standby. The [verifier](../../../../../cohesive_evals/order_recovery_dispatch.py) checks the missing revisions, WAL positions, ownership transfer, HTTP calls, provider effects and terminal replay. The driver reads every final snapshot again on the last primary.

The operation identity and claim survived in all cases. The simulated provider survived in the driver process. Both PostgreSQL servers used separate data directories in one disposable container. Promotion and routing were scripted. Key eviction was an explicit intervention. The trial measures neither an expiry duration nor the probability of duplicate charges in production.

## Replay

[Inputs](inputs.json) pin the software, supervisor and archives. The [summary](summary.json) is derived from the [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) trials.

From the evaluation root with Python 3.13, run

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --dispatch-loss
python3 -m unittest tests.test_order_placement -k order_recovery_dispatch_loss
```

For a fresh collection in the [dedicated guest](../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-dispatch-loss` to the module command. Use the supervisor only inside the disposable database container created by the harness.
