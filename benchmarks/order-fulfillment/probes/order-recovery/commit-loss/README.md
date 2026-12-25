# Losing a PostgreSQL checkpoint reply

Across three qualifying native trials, **all 18 orders completed with exactly one reservation, one payment and one booking**. Twelve original workers exhausted their three-attempt budget and returned `CommitOutcomeUnknown`. PostgreSQL had committed six of those writes and rolled back six. The stored order determined the recovery path.

| Interrupted checkpoint | PostgreSQL outcome | Recovery | Orders |
| --- | --- | --- | ---: |
| Payment acknowledgement, brief interruption | Rolled back | Same worker applied the original commit on retry | 3 |
| Payment acknowledgement, brief interruption | Committed | Same worker received the saved commit receipt on retry | 3 |
| Payment acknowledgement, reconnect denied | Rolled back | Fresh worker looked up the provider charge before booking | 3 |
| Payment acknowledgement, reconnect denied | Committed | Fresh worker admitted the saved payment reply without lookup | 3 |
| Completion, reconnect denied | Rolled back | Fresh worker consumed the queued booking reply and finished | 3 |
| Completion, reconnect denied | Committed | Fresh worker replayed the terminal receipt without changing the revision | 3 |

There were three payment lookups and no repeated provider submissions. A final replay of each order in another process preserved the completed checkpoint and made no HTTP calls. No SDK changes were needed.

## How the failure is induced

The [fixture](matrix/CommitFault.cs) creates a new `shipping_cut` database in a disposable PostgreSQL container. The shipping model and HTTP adapter are shared with the earlier studies. A [store wrapper](commit-loss.patch) targets the payment acknowledgement before inbox admission or the final activation after booking. The SDK controls retries and receives real Npgsql exceptions.

- **Before commit**, a deferred trigger waits for an advisory lock during `COMMIT`. The controller verifies the tagged session is waiting on that lock, then terminates only that backend. PostgreSQL returns `57P01`.
- **After local commit**, the selected session requests synchronous replication to an absent standby. Ordinary sessions use local durability. The controller waits for `SyncRep` during `COMMIT`, then terminates the tagged backend before the client receives success. The independent observer verifies the committed revision even when the worker cannot reconnect.
- **During the longer outage**, the control connection disables new connections to the test database before terminating the selected backend. Both retries use new connections and receive PostgreSQL `55000`. The [worker](matrix/Worker.cs) restores admission after returning from the runtime. A fresh process resumes the same start receipt after the three-second worker lease expires.

The wrapper rejects retries with a different commit object. The [driver](matrix/Program.cs) observes PostgreSQL from outside each worker and records the simulated provider's calls separately from applied effects. The [verifier](../../../../../cohesive_evals/order_recovery_commit_loss.py) checks the before/after revision delta, original worker disposition, exact operation receipts, ownership and fence, activation evidence, queued and consumed replies, and provider sequence. [Negative tests](../../../../../tests/test_order_placement.py) mutate the archive in memory to exercise these checks.

This is a correctness study of connection loss and denied reconnection. The database server and provider ledger survive. The replication wait controls timing. There is no standby, promotion, disk loss or database restart. The tests make no latency or throughput claims.

## Reproduce

The [manifest](inputs.json) pins the [merged SDK](https://github.com/cohesivesystems/cohesive/commit/bfc103bf286a8ad7d444162c82a1a020337670cf), sources, overlay, images, binaries, PostgreSQL settings and trial digests. The [report](summary.json) derives from [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz). The [exclusion log](excluded.json) records 3 extra rotations above the physical host CPU limits. Replay verifies their behavior and exclusion reason separately.

An initial development run tried to disable connections from inside the target database. PostgreSQL rejected that setup. The corrected fixture uses a separate control database and propagates setup errors separately from ambiguous writes. Only the corrected fixture was used for the trial rotations.

Replay from the eval root using Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --commit-loss
python3 -m unittest tests.test_order_placement -k order_recovery_commit_loss
```

For fresh collection use the [dedicated guest](../../order-placement/README.md) with the pinned SDK checkout and append `--sdk /path/to/cohesive --work /new/scratch/commit-loss` to the module command. Use the disposable database provisioned by the harness. The fixture creates a database, changes its connection policy and terminates its own tagged sessions.
