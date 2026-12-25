# Cancellation during payment and interrupted compensation

All **18 orders** reached `Cancelled` with cancellation acknowledged. The provider recorded 18 reservations and 18 inventory releases, 15 charges and 15 reversals, three refused payments and no bookings. Every charged order reversed the payment before releasing inventory. All six workers that exited during compensation were replaced without repeating a correction.

## What raced

Three native trials rotated six schedules against fresh PostgreSQL databases. Each schedule ran once per trial. The [driver](matrix/Program.cs) controls when the provider can answer an authorization request. The [worker](matrix/Worker.cs) issues a durable `CancelAsync` command to the owning runtime. It replays the same command immediately and checks the persisted revision before allowing the HTTP response to proceed.

| Schedule | State when cancellation is accepted | Required recovery | Orders |
| --- | --- | --- | ---: |
| Early | Payment request in flight, charge still pending | The charge succeeds late. Reverse it and release inventory. | 3 |
| Lost reply | Provider has charged, response pending | The provider returns a timeout. Look up the charge before reversing it. | 3 |
| Refused | Payment request in flight | The provider declines. Release inventory without a payment reversal. | 3 |
| Queued | Successful payment reply already in the inbox | Cancellation consumes the reply and schedules reversal. | 3 |
| Reversal interrupted | Payment still pending | The provider charges late. The worker exits after reversal. Recover by lookup, then release inventory. | 3 |
| Release interrupted | Payment still pending | The worker exits after inventory release. Recover by lookup and finish cancellation. | 3 |

These are controlled interleavings. In the queued case, the worker stops after three request cycles and checks for one unconsumed reply. In the other five, the provider waits for cancellation while the request is in flight. The original worker must observe `Cancelling` and `Compensating`. The test checks the next outstanding request independently in both situations.

## Evidence and limits

The [fixture patch](cancellation.patch) enables the SDK’s `CompensateOnCancellation` policy on the shared shipping model. The provider records calls separately from applied effects and checks the idempotency key on each lookup. The [replay](../../../../../cohesive_evals/order_recovery_cancellation.py) checks each caller, action and payload. The reversal must carry the authorization receipt, and the release must carry the reservation receipt. An extra POST fails the check even if the provider deduplicates it.

In the interrupted cases, the original process exits with code 79 after receiving the provider's correction receipt and before returning it to the runtime. A separate store observer must find that operation still dispatched and the cancellation unfinished. After the three-second lease expires, a fresh process acquires the next fence, reconciles the correction and completes the order. The original provider ledger and database survive.

The verifier compares the SDK's `InspectCompensation` result with the expected forward and corrective outcomes. It checks model-bound activation evidence, the terminal trace, consumed replies, the original cancellation command ID and each operation's attempt and reconciliation counts. A fresh process replays the start receipt for every order. It must return the same terminal evidence with no HTTP calls or revision change.

This tests a simulated provider with receipt lookup and deduplication. It does not cover failure of the provider ledger, database failover, denial of a reversal or cancellation after booking. The deliberate delays make these correctness results unsuitable for latency comparisons.

## Reproduce

The [manifest](inputs.json) pins [SDK 29d0490b](https://github.com/cohesivesystems/cohesive/commit/29d0490b2fc7da58cce97efdf3ce128659075834), shared sources, patch, assemblies, images and trial hashes. The [summary](summary.json) follows from the [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) trials. All three runs qualified on the first attempt.

Run from the eval root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --cancellation
python3 -m unittest tests.test_order_placement -k order_recovery_cancellation
```

For a fresh native collection, use the [dedicated Linux guest](../../order-placement/README.md) and append `--sdk /path/to/cohesive --work /new/scratch/shipping-cancellation` to the module command. The build helper copies the shared project, model and adapter into scratch before applying the fixture patch.
