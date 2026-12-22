# Shipping orders through a durable process

[Recovery host crashes and repeated failover](host-recovery/README.md) showed why a host must reconfirm the guard after database rollback. Repeating the instruction recovered nine original payments across two host crash boundaries and a second promotion. Trusting the previous confirmation duplicated all three control payments.

[SDK reconciliation after claim loss and a worker crash](sdk-guard/README.md) kept all six replacements from submitting a payment. Three recovered original receipts and three escalated unpaid orders. All three unguarded orders with evicted keys were charged twice.

[Loss of the first payment claim](claim-loss/README.md) reset the observed attempt number to one. With the provider key evicted, all three ordinary retries charged twice. A recovery host that required a reference lookup recovered all three existing charges and held three genuinely unpaid orders for review.

[Payment recovery by business reference](payment-reference/README.md) avoided resubmission after both dispatch and the provider key were lost. Six orders recovered their original receipts and completed. Three remained unbooked for review while the provider was unavailable. All nine had one simulated charge each.

[Lost payment dispatch](dispatch-loss/README.md) caused six payment resubmissions with the original key. Three retained keys prevented duplicate charges. Three deliberately evicted keys led to a second simulated charge each, even though every order completed.

[Asynchronous standby lag](lag/README.md) lost one locally acknowledged checkpoint per order. All nine orders recovered without duplicate submissions. Three completed orders briefly appeared unfinished, and three lost payment receipts required a provider lookup.

[Standby promotion](promotion/README.md) covered 18 primary failures with the relevant WAL flushed on a physical standby. Every order completed with one reservation, payment and booking. Earlier orders retained their terminal snapshots through subsequent promotions.

[PostgreSQL crash recovery](restart/README.md) covered 18 abrupt server exits at payment acknowledgement, inbox admission and order completion. All 18 orders survived recovery and later restarts with one reservation, payment and booking each.

[PostgreSQL commit loss](commit-loss/README.md) covered 18 orders. Twelve workers exhausted their retry budget with an unknown outcome. Six writes had committed and six had rolled back. Every order completed with one reservation, charge and booking.

[Operator intervention](intervention/README.md) covered 15 failed or ambiguous corrections. Six cancellations completed after verified provider outcomes. Nine confirmed refusals ended in review with outstanding obligations. No correction was submitted twice.

[Payment cancellation](cancellation/README.md) covered 18 orders, including six interruptions during compensation. All 15 charges were reversed before releasing inventory. Three refused payments required only inventory release. No order was booked.

[Four contenders](contenders/README.md) raced for the same expired lease. Each of 18 contests produced one winner. After six forced exits during payment reconciliation, a fresh winner repeated the lookup. All 12 orders completed with one charge each.

[Competing workers](takeover/README.md) verified nine orders across live renewal and worker takeover. A replacement reconciled each interrupted payment and retried only after confirmed absence. Six stale workers returned without changing the completed order.

[Bounded checkpoint reuse](parallel/cache/README.md) increased paired throughput by 28.7% at four lanes and 32.7% at eight with one shared PostgreSQL adapter. One-lane throughput fell 3.5% across two sweeps. The [adjacent-order comparison](parallel/cache/serial/README.md) found similar single-worker costs and evidence of unequal host load in the earlier sweeps.

[Concurrent shipping](parallel/README.md) measured **3.11×** paired throughput at eight lanes versus one, with median latency rising from **350 to 879 ms**. The sweep covers 648 independent PostgreSQL orders with equal numbers of clean payments, lost replies and retries.

[Write stall investigation](storage/stalls/README.md) traced eight reproduced delays to PostgreSQL synchronizing its write-ahead log. The latest alternating comparison retained 13 stalls on the parent and none on the candidate. The clean order median moved from 354 to 299 ms. No SDK or durability setting changed for this comparison.

[Checkpoint reconstruction](storage/loads/README.md) reduced median clean orders from **337 to 289 ms** in alternating trials. The initial comparison measured **339 to 320 ms** with intermittent write stalls. Separate worker allocation controls measured **214 to 202 MB**.

[PostgreSQL page persistence](storage/pages/README.md) lowered the clean order median from **399 to 339 ms** and worker allocations from **221 to 214 MB**. The comparison includes fresh and pre-existing page table diagnostics.

[Envelope validation](storage/commits/README.md) reduced the clean PostgreSQL median again, from **726 to 399 ms**, and worker allocations from **541 to 221 MB**. The results below describe the earlier checkpoint study.

[Checkpoint reuse on SDK #1205](storage/README.md) lowered the clean PostgreSQL median from **940 to 726 ms** and worker allocations from **629 to 541 MB** against its parent. That comparison covers clean orders, lost replies, retries and worker restarts.

## Initial measurements

A clean three-step order took **951 ms** at the median with PostgreSQL and **335 ms** with the in-memory reference store. The worker spent 754 ms inside the PostgreSQL store and 35 ms waiting on HTTP. A second server GC run measured 957 ms, 760 ms and 35 ms respectively. The first optimization to investigate is the cost of loading and committing checkpoints.

## Work per order

The [authored process](matrix/Shipping.cs) uses Cohesive [`302686a1`](https://github.com/cohesivesystems/cohesive/commit/302686a1d02d9340771fb7d694a9b245c11fa076) to reserve stock, authorize payment and book a carrier. All three requests have compensation bindings. Each trial starts an HTTP service with a fixture ledger in one Linux process and runs the [worker](matrix/Worker.cs) in a separate process. Each HTTP request, including a reconciliation lookup, incurs a 10 ms service delay. The service and worker use loopback. Only the worker connects to PostgreSQL.

| Scenario | Observed payment behavior | PostgreSQL median | In-memory median | PostgreSQL repeat | In-memory repeat |
| --- | --- | ---: | ---: | ---: | ---: |
| Clean | One successful POST | 951 ms | 335 ms | 957 ms | 329 ms |
| Lost reply | POST applied, HTTP 504, GET confirmed payment | 1,109 ms | 374 ms | 1,074 ms | 372 ms |
| Retry | HTTP 504 before applying, GET confirmed absence, second POST applied | 1,453 ms | 445 ms | 1,431 ms | 455 ms |

The in-memory run uses the same durable interpreter, request bindings, service and evidence policy. It isolates the cost of changing the store. It cannot recover from process loss. The fixture models shipping after placement. It supplies synthetic order IDs and downstream services, and measures no basket placement work. The atomic and durable results answer different questions.

### Where time goes

| PostgreSQL store method | Clean calls | Clean time | Lost reply time | Retry time |
| --- | ---: | ---: | ---: | ---: |
| Commit | 19 | 368 ms | 403 ms | 527 ms |
| Load | 36 | 217 ms | 253 ms | 362 ms |
| Acquire worker | 13 | 80 ms | 100 ms | 129 ms |
| Renew worker | 12 | 92 ms | 115 ms | 149 ms |
| All store calls, including initialization | 81 | 754 ms | 874 ms | 1,174 ms |
| HTTP | 3 | 35 ms | 46 ms | 59 ms |

The [store wrapper](matrix/MeasuredStore.cs) measures inclusive SDK method times. A single store call can involve multiple SQL round trips. Each cell is a separate median, so rows need not sum to the totals. On clean orders the in-memory provider spent 156 ms in commits with sub-millisecond loads. A retry brought the median count of store calls to 107.

The PostgreSQL adapter routes [loads](https://github.com/cohesivesystems/cohesive/blob/302686a1d02d9340771fb7d694a9b245c11fa076/src/adapters/Cohesive.Adapters.Postgres/PostgresProcessDurableStore.cs#L138-L146) through [aggregate reconstruction and paging](https://github.com/cohesivesystems/cohesive/blob/302686a1d02d9340771fb7d694a9b245c11fa076/src/adapters/Cohesive.Adapters.Postgres/PostgresProcessDurableStore.cs#L268-L318). For example, even a read rebuilds an in-memory store and computes the replacement pages before detecting unchanged content. The benchmark measures the complete method. Separating reconstruction, serialization, validation and SQL time needs a follow-up profile.

## Correctness and restart

In each fresh database a worker exits immediately after the payment service confirms the authorization and before the runtime receives the response. The service remains up. After four seconds, a different OS process resumes the original receipt using PostgreSQL. The worker lease and operation claim each last three seconds. The second worker reconciles the outstanding payment, books shipping and replays the terminal order without additional HTTP calls. This is an untimed check of worker loss with a surviving service and database.

Each order must have four activation receipts, three accepted operations, three consumed replies and a terminal trace. The [offline verifier](../../../../cohesive_evals/order_recovery.py) checks the service log separately for the exact sequence of attempts, lookups and effects. Reusing an operation with a different idempotency key fails at the service. Each successful order has exactly one applied stock reservation, authorization and booking, including retries and restarts. The experiment covers recovery from ambiguous delivery. Business refusal and compensation remain untested here.

## Measurements and limitations

Each profile uses three fresh databases. Each worker runs three warmups per scenario and store, including terminal replay, then three rounds of four new orders for each of the six combinations. Each profile includes 216 timed orders, 54 warmups and three separate worker restarts with a surviving PostgreSQL instance per trial. Scenarios rotate and the provider order alternates. Each result is the median of 36 sequential orders. The summaries also pair four-order batch medians within each database and round. Sample size and serial execution limit conclusions to typical service time. Capacity and p99 need a larger concurrent experiment.

The clock runs from the first call to `RunRequestsAsync` through any required resumes until terminal completion. It excludes process startup, compilation, schema creation, input receipt construction, terminal replay and fixture assertions. The server GC [initial trials](precise/summary.json) and [counter-only repeat](approximate/summary.json) retain all order timings. Both series failed allocation validation. The process-wide precise counter went backwards and the approximate counter sometimes reported zero across complete orders. The verifier retains the identities of affected orders and publishes no allocation statistics from either series.

### Allocation control

The [workstation GC control](workstation/summary.json) repeated the same workload and precise counter with server GC disabled. All three trials passed the counter checks. Each worker runs one order at a time. Allocations are cumulative managed bytes in that worker, including measurement overhead and any background work. They exclude the service and database processes. They do not measure resident memory.

| Scenario | PostgreSQL MB/order | Within store | Within commits | Within loads | In-memory MB/order |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 629 | 489 | 243 | 143 | 292 |
| Lost reply | 708 | 552 | 262 | 164 | 316 |
| Retry | 942 | 757 | 339 | 241 | 378 |

Here MB means 1,000,000 bytes. Keep the allocation control separate from the server GC timings above. Its clean PostgreSQL median was 1,099 ms. The measured difference between builds does not establish why the other counters failed.

### Collection and replay

A dedicated 18-vCPU Linux VM on the Mac ran PostgreSQL 17.10 on CPUs 10–17 and the service and workers on 2–9, each container limited to 3 GiB and zero swap. The existing quiet-host check requires a quiet minute before measurement and monitors physical CPU every five seconds. Three [workstation attempts](excluded.json) exceeded the external CPU limits (10% average or 15% over six samples). The fixture repeated those indices. No latency outlier was removed.

The [initial build](precise/inputs.json) uses the unmodified driver. The [approximate counter repeat](approximate/inputs.json) applies [one patch](approximate.patch). The [allocation control](workstation/inputs.json) applies [its own patch](workstation.patch) to the initial driver. All profiles pin the SDK, sources, assemblies and raw files. During development a short restart wait with a one-minute operation claim returned `LeaseHeld`. The measured fixture waits longer than both leases and explicitly resumes the original receipt when the runner yields at reconciliation or retry.

From the repo root with Python 3.13, replay without a database.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
for profile in precise approximate workstation; do
  python3 -m cohesive_evals.order_recovery "$probe" --profile "$profile"
done
python3 -m unittest tests.test_order_placement -k order_recovery
```

For a fresh collection, use the [order placement VM setup](../order-placement/README.md) and set `DOCKER_HOST` and `COHESIVE_BENCH_VM_PID` to that VM's socket and krunkit PID. Supply a checkout containing the SDK pin and a new directory per profile.

```sh
python3 -m cohesive_evals.order_recovery "$probe" --profile precise \
  --sdk /path/to/cohesive --work /new/scratch/durable-precise
```
