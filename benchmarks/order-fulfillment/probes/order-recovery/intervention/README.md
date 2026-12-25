# When compensation needs an operator

These [five schedules](intervention.patch) extend the [cancellation study](../cancellation/README.md). They ask when a durable order can safely continue after a reversal or inventory release fails. The model starts each order by reserving inventory and authorizing payment. Cancellation arrives before the charge completes. The charge succeeds and the process starts compensation.

| Schedule | What the provider did | What the process learned | Final state | Orders |
| --- | --- | --- | --- | ---: |
| deny-revoke | Refused reversal | Immediate refusal | Payment and reservation still held | 3 |
| deny-release | Reversed payment, refused release | Immediate refusal | Reservation still held | 3 |
| hold-revoke | Reversed payment | Operator verified reversal after outage | Stock released, cancelled | 3 |
| hold-release | Reversed payment and released stock | Operator verified release after outage | Cancelled | 3 |
| hold-denial | Refused reversal | Operator verified refusal after outage | Payment and reservation still held | 3 |

**Six orders finished cancellation and nine ended in `CancellationFailed` with the declared `review` result.** Each refusal left a visible outstanding obligation. No shipment was booked. No worker resubmitted a correction or released inventory after a refused reversal.

## Outage and intervention

For nine orders the provider withheld the correction result (HTTP 504) and returned 503 on reconciliation. The SDK recorded an unresolved lookup and required escalation. The request driver returned `Unsupported` because automatic execution could go no further. The stored order remained in `Cancelling` with an open compensation wait.

Two fresh workers each waited out a three-second lease interval, checked provider availability and attempted to resume the order. Across 18 unavailable audit requests the observer saw no change in checkpoint revision, ownership, evidence or effects. The second probe finished **9.32–9.54** seconds after the original worker exited. These are controlled outages spanning multiple lease intervals.

The driver then made the provider's audit endpoint available. A [simulated operator](matrix/Review.cs) checked the provider decision using the original idempotency key and submitted a typed outcome and ticket through [SDK #1263](https://github.com/cohesivesystems/cohesive/pull/1263). The runtime fenced out a stale attempt, applied the valid decision once, replayed its duplicate and rejected changed evidence. A replacement worker could release stock only after the payment reversal was confirmed. A fresh process replayed the operator decision and start receipt after completion. It preserved the revision and made no additional service calls.

The [verifier](../../../../../cohesive_evals/order_recovery_intervention.py) checks provider calls and balances, saved operations, ownership, evidence, consumed replies and terminal outcomes. The [negative tests](../../../../../tests/test_order_placement.py) alter the saved records to check these assertions.

## Scope and reproduction

These trials exercise PostgreSQL persistence with a simulated provider and a scripted trusted operator. The host remains responsible for authorization and authenticating provider evidence. A confirmed refusal ends the cancellation attempt. The workload leaves any manual refund or inventory repair to a separate procedure. It does not test database failure, loss of provider records, multi-hour outages or latency.

The [manifest](inputs.json) pins [SDK 412c063b](https://github.com/cohesivesystems/cohesive/commit/412c063b8f1536a79d50bc2d0c69d216346e8fc8), sources, patches, runtime images and trial digests. The [report](summary.json) covers the [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) rotations against fresh databases. The [excluded archive](excluded.json) records 2 additional runs that exceeded the physical CPU limits. Replay checks those orders separately.

Replay from the eval root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --intervention
python3 -m unittest tests.test_order_placement -k order_recovery_intervention
```

For a fresh run, use the [dedicated Linux guest](../../order-placement/README.md) and append `--sdk /path/to/cohesive --work /new/scratch/shipping-intervention` to the module command. The SDK checkout must contain the pinned commit. The build copies the shared cancellation sources before applying the two overlays.
