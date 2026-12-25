# Competing shipping workers on PostgreSQL

All **nine orders** completed with one reservation, one charge and one booking each. Across three fresh databases, a live owner kept its lease three times. The replacement took over six paused orders, and all six resumed owners returned `StaleFence` without changing the replacement’s committed revision. Replaying each order in a third process issued no HTTP calls and left the revision unchanged.

| State when the payment response is withheld | Challenger result | Payment POSTs per order | Applied charges | Booking worker |
| --- | --- | ---: | ---: | --- |
| Original worker still renewing | `LeaseHeld` | 1 | 1 | Original |
| Original paused, provider already charged | Lookup found the charge | 1 | 1 | Replacement |
| Original paused, provider confirmed absence | Lookup then one retry | 2 | 1 | Replacement |

These are correctness results. The fixed four-second hold and process startup make this unsuitable for latency or throughput comparisons. [SDK `29d0490b`](https://github.com/cohesivesystems/cohesive/commit/29d0490b2fc7da58cce97efdf3ce128659075834) contains the merged bounded checkpoint readers. The test uses independent PostgreSQL adapters and connection pools, so correctness depends on persistent ownership across processes.

## How the race works

The [controller](takeover.patch) runs the existing [shipping model](../matrix/Shipping.cs) and HTTP effect ledger. All workers use the same order ID and acceptance time. The ledger records each call, caller and applied effect and rejects a changed idempotency key. After the first payment decision, the provider withholds the response until the challenger exits.

- In the live control the SDK renews ownership while waiting on HTTP. After four seconds the challenger still sees a live three-second lease and must make no service calls.
- In the two takeover cases the Linux controller stops only its own original child with `SIGSTOP` after the provider decides. PostgreSQL, the HTTP ledger and the controller stay live. After four seconds the challenger has to obtain a higher fence, reconcile the pending attempt and complete the order. The controller reads the durable result before releasing the response and resuming the old owner with `SIGCONT`.
- A separate observer loads PostgreSQL state before and after the wait, after the challenge, after the original exits and after fresh replay. The worker checks three accepted operations, three consumed replies, four activations bound to the compiled model and a terminal trace. The [offline checks](../../../../../cohesive_evals/order_recovery_takeover.py) separately verify lease ownership, fences, revision order, outcomes, history and the identities of the workers that contacted the provider.

The runtime can yield `Unsupported` at a recovery boundary. The driver resumes the same start only for `ReconciliationRequired` or `RetryEligible`. The archive retains each intermediate disposition and requires the exact sequence and a successful completion. An unresolved outcome fails verification.

The effects ledger is in the surviving HTTP service’s memory. This test covers process suspension and late return with a surviving PostgreSQL instance and a provider that supports lookup and deduplication. It leaves provider failure, database failover and simultaneous acquisition by several challengers for separate studies.

## Replay

The [manifest](inputs.json) pins the SDK, driver, assemblies and native images. [First](first.json.gz), [second](second.json.gz) and [third](third.json.gz) rotate the three cases so each runs first once. The [summary](summary.json) follows from the checked raw records. One [additional attempt](excluded/third-0.json.gz) exceeded the [host CPU limit](excluded.json). Replay checks its outcomes separately.

Run the following from the eval root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe"
python3 -m unittest tests.test_order_placement -k order_recovery_takeover
```

For new native runs, use the [dedicated Linux guest](../../order-placement/README.md) and append `--sdk /path/to/cohesive --work /new/scratch/shipping-takeover` to the module command. Setup and worker launch failures stop collection. Only verified outcomes count.
