# PostgreSQL crashes during order checkpoints

**All 18 orders completed after their PostgreSQL server crashed.** Each had one stock reservation, one payment and one booking. The provider received no duplicate submissions. All 18 workers reported `CommitOutcomeUnknown` after losing the connection and receiving two connection refusals.

Three qualifying trials started with separate PostgreSQL clusters. Each trial rotated six cases on its own cluster, killing and restarting the server once per order. The driver reopened every order after the sixth restart. All retained their exact terminal snapshots, including the stored revision, activation count, receipts and worker fence.

## What survived

For each write, the crash happened three times before local commit and three times after local commit but before the worker received the result. The stored revision advanced by zero in the nine rolled-back cases and by one in the nine committed cases.

| Interrupted write | Before local commit | After local commit |
| --- | --- | --- |
| Acknowledge payment | The provider had charged the order. The replacement looked up the original payment and saved the receipt. | The saved receipt was ready for inbox admission without another provider call. |
| Admit the payment reply | The receipt was saved. The replacement admitted the reply to the inbox. | The inbox already contained one unconsumed payment reply. The replacement consumed it. |
| Complete the order | The booking reply was queued. The replacement consumed it and finished. | The completed order replayed without another revision or lease change. |

The three payment lookups occurred only when the acknowledgement rolled back. All other recovery paths used the durable record. A fresh process replayed each terminal order without issuing any provider requests. The [merged SDK](https://github.com/cohesivesystems/cohesive/commit/bfc103bf286a8ad7d444162c82a1a020337670cf) required no changes.

## Crash evidence

The [overlay](restart.patch) reuses the [connection-loss study](../commit-loss/README.md). The fixture forces a database checkpoint before each order. A deferred trigger holds the selected transaction at an advisory lock before commit. For the other cut, the session requests synchronous replication to an absent standby and waits at `SyncRep` after local commit. Ordinary sessions use local durability.

The [supervisor](supervisor.sh) runs inside the disposable database container. It independently matches the armed backend and its commit wait, verifies its child against the data directory's postmaster PID, and sends that postmaster `SIGKILL`. It checks exit status 137 and keeps the server down for three seconds. It then starts PostgreSQL on the same volume and requires the unclean shutdown and WAL redo messages from that startup.

The [observer](matrix/Server.cs) records the cluster identifier, postmaster start times, process IDs and write-ahead log positions. The [offline verifier](../../../../../cohesive_evals/order_recovery_commit_loss.py) checks that each restart follows the previous one, that redo started at the preceding checkpoint's redo position and made progress, and that recovery finished with the expected checkpoint. It also checks `fsync`, full-page writes, worker ownership, provider calls, inbox contents and model-bound activation evidence. [Negative tests](../../../../../tests/test_order_placement.py) cover corrupted crash evidence, duplicate replies and a changed earlier order.

The host kernel, database volume and simulated provider ledger survive each crash. There is no standby promotion, host power loss or physical storage damage. The intentional waits make these correctness results unsuitable for timing comparisons.

## Reproduce

[Inputs](inputs.json) pin the SDK, worker sources, both overlays, binaries, PostgreSQL command and images. The [summary](summary.json) is derived from [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz). 3 additional trials exceeded the physical host CPU limits. The [excluded data](excluded.json) are verified separately.

Replay from the eval root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --restart
python3 -m unittest tests.test_order_placement -k order_recovery_restart
```

For a fresh collection in the [dedicated Linux guest](../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-restart` to the module command. The SDK checkout must contain the pinned commit. The harness supplies a new PostgreSQL container per trial. The supervisor is only for those disposable containers.
