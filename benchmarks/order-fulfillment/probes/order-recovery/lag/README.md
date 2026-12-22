# Promotion after losing an acknowledged checkpoint

**All nine orders recovered, even though the promoted database lost one acknowledged revision per order.** In three cases the old primary already showed a completed order. The new primary showed unfinished work until a fresh worker consumed the surviving booking reply. A successful local store commit did not guarantee that the result remained visible across failover.

Each of three native trials used a fresh PostgreSQL cluster. The harness rotated three orders through consecutive promotions from timeline 1 to timeline 4. The [SDK](https://github.com/cohesivesystems/cohesive/commit/bfc103bf286a8ad7d444162c82a1a020337670cf) ran unchanged.

| Missing write | Old primary | Standby at promotion | How the new worker finished |
| --- | --- | --- | --- |
| Payment receipt | Charge acknowledged | Payment dispatched | Looked up the existing charge and saved its receipt |
| Payment inbox admission | Reply accepted | Receipt saved | Admitted the saved reply without contacting the payment provider |
| Terminal checkpoint | Order completed | Booking reply waiting | Consumed the reply and completed the order again |

The simulated provider recorded one reservation, one payment and one booking per order. It counted submissions separately from effects so duplicate submissions would be visible even if the provider deduplicated them. The only extra calls were three payment lookups.

## Establishing the loss

The [previous promotion study](../promotion/README.md) kept the relevant WAL on the standby. Here the [worker](matrix/CommitFault.cs) uses ordinary local commits and an asynchronous physical standby.

1. The [driver and observer](lag.patch) check the replication source, cluster identity and timeline. The worker waits for the standby to replay the preceding writes. It redirects the WAL receiver to a nonexistent local socket and checks both ends of the disconnected stream.
2. The worker executes one selected SDK commit. It records the store disposition and revision, then exits with code 79 before the next activation. The driver independently reads both servers. The old primary must show the applied revision and the standby must still show its predecessor.
3. The [supervisor](supervisor.sh) verifies the driver's signal and the disconnected receiver. The receive position must be unchanged since disconnection and at or before the primary's pre-write insertion position. The primary must have flushed beyond that position. The supervisor checks its child PIDs, kills the primary with SIGKILL, waits for exit 137 and promotes the existing standby.
4. The [verifier](../../../../../cohesive_evals/order_recovery_commit_loss.py) compares the standby snapshot with the first read after promotion. After lease expiry a new worker takes ownership with a higher fence. A separate process replays the completed order. The driver rereads every terminal snapshot after the final promotion.

**Limits.** The store returned `Applied` to the probe. We did not send an order-completion response to an external customer. Only one checkpoint was withheld. The earlier dispatch record, operation identity, provider ledger and host survived. Both servers ran in one disposable container with separate data directories. Promotion and routing were scripted. The study does not establish recovery if the dispatch record also disappears, the provider cannot reconcile, or two primaries accept writes. It measures correctness only.

## Reproduce

[Inputs](inputs.json) pin the worker, overlays, supervisor, server settings, SDK and images. The [summary](summary.json) is derived from the [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) trials.

From the eval root with Python 3.13, run

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --lag
python3 -m unittest tests.test_order_placement -k order_recovery_lag
```

For fresh collection in the [dedicated guest](../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-lag` to the module command. Run the supervisor only in the disposable database container created by the harness.
