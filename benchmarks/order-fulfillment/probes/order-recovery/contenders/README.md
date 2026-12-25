# Four workers competing for an expired shipping lease

**Each of 18 contests produced one winner.** The other 54 workers returned `RevisionConflict` and made no provider calls. Six winners exited during payment reconciliation. In all six cases a new winner repeated the lookup and safely finished the order. Across 12 orders there were 12 reservations, 12 charges and 12 bookings.

Each native trial used a fresh PostgreSQL database. The [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) trials rotated the four scenarios below. Counts in the last four columns are per order.

| Payment state | First winner | Orders | Contests | Provider lookups | Payment POSTs | Applied charges |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Charged | Finishes | 3 | 1 | 1 | 1 | 1 |
| Absent | Finishes | 3 | 1 | 1 | 2 | 1 |
| Charged | Exits after lookup | 3 | 2 | 2 | 1 | 1 |
| Absent | Exits after lookup | 3 | 2 | 2 | 2 | 1 |

## What the checks establish

The [native driver](contenders.patch) extends the [single-challenger fixture](../takeover/README.md) with the same [SDK commit](https://github.com/cohesivesystems/cohesive/commit/29d0490b2fc7da58cce97efdf3ce128659075834). The HTTP service decides whether to charge, then withholds its response. The controller pauses the original worker and waits four seconds for its three-second lease to expire.

1. Each of four separate Linux processes loads the order using its own PostgreSQL connection pool. The driver holds each process just before its first lease acquisition. It releases them only after all four report the same order and revision. The [replay](../../../../../cohesive_evals/order_recovery_takeover.py) uses Linux monotonic timestamps to require that all four calls overlap. This establishes concurrency at the adapter boundary. Database lock scheduling can serialize the writes.
2. One worker acquires the next fence, the ownership number PostgreSQL uses to reject stale writes. All four must agree on that number and the winner. The provider ledger identifies the caller for every lookup, payment and booking.
3. In crash cases, the winning worker reads the lookup response and exits with code 78 inside the adapter before returning the observation to the SDK. The observer must still find `ReconciliationRequired`, one payment attempt and zero saved reconciliations. Four fresh contenders then race for this expired lease. The next winner repeats the lookup. Only confirmed absence permits another payment POST.
4. The terminal checkpoint must contain exactly one committed reconciliation despite two external lookups in each crash case. The workers check all four model-bound activations, three accepted operations, consumed replies and terminal trace. The original owner must return `StaleFence` or `LeaseHeld`. A fresh process must replay without HTTP. Neither may change the winning revision.

The original owners returned `StaleFence` 9 times and `LeaseHeld` 3 times. The initial check expected only `StaleFence`. Trial one exposed the second rejection path. While [renewing ownership](https://github.com/cohesivesystems/cohesive/blob/29d0490b2fc7da58cce97efdf3ce128659075834/src/Cohesive.Storage/Processes/ProcessDurableRuntime.Operations.cs#L1160-L1169), a worker can detect a changed fence. When the [HTTP result arrives first](https://github.com/cohesivesystems/cohesive/blob/29d0490b2fc7da58cce97efdf3ce128659075834/src/Cohesive.Storage/Processes/ProcessDurableRuntime.Operations.cs#L820-L833), the runtime can instead try to acquire ownership again and encounter the winner’s live lease. The archive records the returned disposition. It does not trace the scheduler. Both paths require the same unchanged checkpoint and exact service history. The original one-challenger archive retains its own expectations.

Every trial keeps the provider ledger and database running. This exercises process exits and late replies with a provider supporting idempotency and lookup. It leaves provider data loss, database failover and a crash after committing reconciliation for separate tests. Forced waits and process startup make these correctness results unsuitable for latency comparisons.

## Verification

The [manifest](inputs.json) pins both overlays, SDK revision, assemblies, host images and raw trial hashes. The [summary](summary.json) reports each contest count, final fence and payment history. All three trials passed the quiet-host gate on the first attempt.

The controller patch gained one line of unchanged context after collection to avoid ending the patch with a blank line. Applying it produced byte-identical C# and project files to those used in the trials. The manifest retains the original patch hash in `collectedOverlaySha256` alongside the published patch hash.

Run these commands from the eval root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --contenders
python3 -m unittest tests.test_order_placement -k order_recovery_contender
```

For a fresh run on the [dedicated Linux guest](../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-contenders` to the module command. Replay without `--contenders` still checks the original one-challenger archive.
