# Primary loss and physical standby promotion

**All 18 orders completed after a primary failure.** Each had one reservation, one payment and one booking. No provider submission was repeated. There were three payment lookups, all for charges whose acknowledgement had not committed.

Three qualifying native trials used separate PostgreSQL clusters. Each trial started on timeline 1 and promoted six successive standbys through timeline 7. The driver read all six orders again on the last primary and verified every terminal snapshot, including ownership, revision, receipts and activation counts. The [SDK](https://github.com/cohesivesystems/cohesive/commit/bfc103bf286a8ad7d444162c82a1a020337670cf) ran unchanged.

## What survived promotion

The primary died during each of three writes on opposite sides of local commit. Both retries against the failed node were refused, so each original worker reported `CommitOutcomeUnknown`. An independent observer read the promoted database before a fresh worker resumed the order.

| Write | Before local commit, three orders per row | After local commit, three orders per row |
| --- | --- | --- |
| Save payment receipt | Look up the existing charge before proceeding | Admit the saved receipt without a lookup |
| Admit payment reply | Put the saved reply in the inbox | Consume the one queued reply |
| Finish order | Consume the outstanding booking reply | Replay the terminal result without a new revision |

Nine interrupted writes were absent on the promoted standby. Nine were present. In every post-commit case the standby had flushed the WAL through the observed primary position while replay was paused. After the primary died, the standby applied the pending WAL and became writable on the next timeline.

## How the trial works

The [supervisor](supervisor.sh) starts independent PostgreSQL processes on separate ports with separate data directories in one disposable database container. Each new standby is seeded with `pg_basebackup` from the current primary and continues physical streaming over a local socket. The [observer](matrix/Server.cs) checks the source, recovery state, cluster identifier, timeline and start time before the worker begins.

The [worker overlay](promotion.patch) reuses the six [restart scenarios](../restart/README.md). A deferred trigger blocks the pre-commit cases. In the post-commit cases, the worker pauses standby replay for the selected transaction, which requests `remote_apply`. The primary must wait for replay before reporting success. Ordinary transactions use local durability.

The supervisor independently matches the worker's backend and wait event. It waits for the standby's flushed receive position to cover the sampled primary flush position. It checks both postmaster PIDs against their data directories, kills only its primary child with `SIGKILL` and confirms exit 137. It resumes replay if paused, promotes the existing standby and records the new timeline. Earlier primaries stay down. The driver explicitly switches to the promoted port for recovery.

The [verifier](../../../../../cohesive_evals/order_recovery_commit_loss.py) links the former standby to the promoted primary and the next replication source. It checks WAL positions, saved revisions, receipts, workload effects and the final reread. [Tests](../../../../../tests/test_order_placement.py) corrupt the evidence to detect wrong promotion targets, missing WAL, broken timeline chains and changed completed orders.

The verifier checks the standby's [receive and replay positions](https://www.postgresql.org/docs/17/functions-admin.html#FUNCTIONS-RECOVERY-INFO-TABLE) separately. In the CPU-excluded `third-1` admission case, the pre-commit standby received through `0/B064000`, replayed through `0/B0626B8` and flushed through `0/B062D60` on the new timeline. The first verifier incorrectly required the new timeline to extend beyond every received byte. The corrected check requires the new flush to pass the last applied record. Post-commit cases additionally require replay through the old primary's observed boundary. No raw data changed.

**Scope.** This tests promotion with the relevant WAL already durable on the standby. The provider ledger, container and guest survive. Port selection and promotion are scripted. The study does not cover missing WAL on an asynchronous replica, automatic routing, split brain, machine loss or recovery time.

## Reproduce

[Inputs](inputs.json) pin both server settings and the complete supervisor, the SDK, worker sources, patches, images and trial hashes. The [summary](summary.json) is derived from [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz). 2 additional trials exceeded the physical host CPU limits. The [excluded data](excluded.json) are verified separately.

Replay from the eval root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --promotion
python3 -m unittest tests.test_order_placement -k order_recovery_promotion
```

For a fresh run in the [dedicated guest](../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-promotion` to the module command. Only use the supervisor in the disposable container created by the harness.
