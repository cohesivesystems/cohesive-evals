# Shared inventory under overlapping admissions

[Issue #206](https://github.com/cohesivesystems/cohesive-evals/issues/206) investigates an HTTP 500 in the [submitted suite](../example-02/guides-claude1/tests.json). **Overlapping outstanding orders on the same stock item reproduced the failure without any host interruption.** The [instrumented runs](observer.json) reported concurrency conflicts during reserve.

## Controls

The [matrix](results.json) has three trials per combination, each with 12 independently acknowledged orders. Each cell below counts terminal HTTP 500 responses among 36 orders. The other responses were successful fulfillment outcomes. Each case used fresh PostgreSQL and scheduler state.

| Stock | Admission schedule | No restart | Two restarts |
| --- | --- | ---: | ---: |
| Shared SKU | Overlapping work | 11/36 | 13/36 |
| Shared SKU | Sequential completion | 0/36 | 0/36 |
| Distinct SKUs | Overlapping work | 0/36 | 0/36 |
| Distinct SKUs | Sequential completion | 0/36 | 0/36 |

All 24 cases reconciled with the ledger. Successful orders had the matching reservation and stock debit. Failed orders had neither a debit nor a reservation. Each trial requested quantities 1 through 12 against 1,000 units per SKU. Exhaustion cannot explain these failures.

The [test-only delta](test.patch) keeps the submitted host lifecycle and client, varies stock and scheduling, and collects every outcome. It removes unrelated scenarios and seed rows. Overlapping work means sending the next POST after acknowledgment without waiting for the prior result. Sequential cases wait for each result. Interrupted cases kill the host after all acknowledgments, restart, kill again 300 ms after readiness and restart again. In sequential cases those kills test retention after completion. Actual overlap varies with scheduling.

## Why orders failed

Four separate [diagnostic replays](observer.json) wrapped the native transition host with a [read-only observer](Program.cs). Each shared-stock replay returned four HTTP 500s and recorded four `storage.entityTransition.operation.concurrency.conflict` diagnostics at `fulfillment/reserve`. Both distinct-stock replays returned zero errors and zero such diagnostics. Counts are per trial. The observer does not correlate individual requests or retry them.

The [PostgreSQL adapter](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/adapters/Cohesive.Adapters.Postgres/PostgresTransitionReceipts.cs#L166-L204) checks the proposed write during commit. After a conditional conflict the [commit protocol](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/Cohesive.Storage/EntityTransitionCommitProtocol.cs#L23-L41) looks for retained evidence for the same operation. When independent orders contend for one inventory row, a different order's successful commit cannot satisfy that lookup. A conflict without a receipt becomes a [failed process operation](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/Cohesive.Storage/EntityTransitionExecutor.cs#L174-L185).

This isolates a conflict in the pinned evaluation version. The existing task promises sequential independent intents. Its scores are unchanged. [SDK issue #682](https://github.com/cohesivesystems/cohesive/issues/682) tracks whether a fresh decision is appropriate under contention while respecting explicit preconditions and replay identity. No retry policy changed here.

## Replay

Use the [pinned prerequisites](../example-02#reproduction) and set PYTHONPATH to the repository root. From the [driver](../../full-stack/driver), run the commands below with fresh directories. Each writes a summary and local logs. No author calls are made.

```sh
python3.13 shared_stock.py /tmp/stock-matrix
python3.13 shared_stock.py /tmp/stock-observer --observe --repeats 1
```

Counts vary with timing. The offline tests verify the recorded matrix and observer evidence.
