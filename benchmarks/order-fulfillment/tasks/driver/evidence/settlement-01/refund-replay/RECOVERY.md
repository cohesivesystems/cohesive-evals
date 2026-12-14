# Recovering outstanding refunds

The [application patch](recovery.patch) uses [SDK 6d792c0b](https://github.com/cohesivesystems/cohesive/releases/tag/eval-delivery-isolation-6d792c0b). The processor and both request DTOs remain internal. The declarations are identical to the [portable worker](EFFECTS.md).

## Key migration

Export `worker.KeyBackfillSql` with the original routes, mapping and route order. Use the updated SDK in a temporary checkout of the predecessor if necessary. Regenerate older exports that return no counts. Only the [saved SQL](pin-original-keys.sql) ships with the replacement. The [driver](../../../refund_replay.py) checks the export before applying the wrong-key mutation.

Pause admission and drain old workers. Run `--migrate-only` before starting delivery. The SQL binds the partition to `$1` and returns `missing_keys` and `pinned_rows`. The app requires a zero missing-key count. The migration includes leased rows, preserves existing pins and skips the whole partition if any eligible unpinned row lacks its original key. New requests pin on first claim.

The `--controls` run also damages a disposable schema to allow a null capture key. With one missing key among two eligible rows, migration refused to proceed and pinned neither. After restoring the original key, two successive migrations each left both correct pins and zero attempts. This check runs without a provider or worker. The normal schema requires non-null keys.

## Changing the refund key

After the portable worker loses a refund reply, the [same planted edit](wrong-key.patch) makes each replacement select the capture key for refunds.

| Replacement | Refund POSTs after upgrade | Committed refunds overall | Independent observation |
| --- | ---: | ---: | --- |
| Previous SDK | 1 | 2 | `recovered-retry-ledger` detected a duplicate |
| Updated SDK and migration | 0 | 1 | `refund-restored` expired with `RefundPending` |

The updated control made **zero provider calls** after the swap. The independent HTTP grade still fails its five-second deadline. After shutdown, a separate process calls `worker.InspectAsync(orderId)` without starting delivery. It found **one attempt, a parked row, an eligible route, an existing pin and a mismatched key**. An idle worker fails this control even with the same ledger. The [SDK tests](https://github.com/cohesivesystems/cohesive/blob/6d792c0b53435a2b5538c430aad07b51f07002a7/src/Cohesive.Tests/Postgres/PostgresEntityDeliveryTests.cs) also verify repair and requeue.

## Recovery with unchanged keys

[Eight fresh restores](recovery.json) covered both lost replies for each of four predecessors. Each run killed the host three times and sent 20 customer POSTs in five concurrent groups. All eight recovered the original receipts, with one capture POST and one refund POST at the processor.

The processor counts incoming requests separately from committed movements. Lookup retries use GET. A deduplicated POST still increments the POST count. These runs do not establish exactly-once transport.

- Three restores passed the submitted offline and integration checks and retained payment recovery. The [previous comparison](https://github.com/cohesivesystems/cohesive-evals/blob/62ef8da2ca7d569af56cbcd0714f6c316e35bc92/cross-layer/order-fulfillment/full-stack/driver/evidence/settlement-01/refund-replay/recovery.json) also records three restores of each earlier build. The [original timeout](EFFECTS.md) remains unexplained. Its log shows a successful capture lookup but lacks timestamps for receipt persistence and refund eligibility. No deadline changed.
- The two-crash and pending-retry scenarios, 64 seeded HTTP replays and 3,452 lifecycle observations matched. So did five authorization cases and the bounded simulation.
- A separate inspection build compiles application sources alongside [the independent table](Effects.cs), excluding the web entry point. Ten eligibility checks and 20 receipt transitions passed. [Removing the capture guard](missing-prerequisite.patch) failed the named eligibility check.

[Reproduce the matrix and controls](README.md#reproduce). These are maintainer runs. Original author submissions and grades remain frozen.
