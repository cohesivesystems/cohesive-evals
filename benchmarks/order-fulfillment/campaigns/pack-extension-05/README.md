# Compact fulfillment starter qualification

[Evaluation #314](https://github.com/cohesivesystems/cohesive-evals/issues/314) · [Replay instructions](../../tasks/pack-extension/README.md) · [Freeze](freeze.json) · [Package hashes](dependency-manifest.json) · [Starter hashes](cohesive-inputs.json)

The default pack panel uses the 28 application packages at [a8bfd322](https://github.com/cohesivesystems/cohesive/pull/984) and the Release CLI at [e55ce398](https://github.com/cohesivesystems/cohesive/pull/972). These are separate development builds. The CLI now identifies the import for `q.Source(domainEntity)` in lookup and beside the call in `cohesive learn atomic-post`. New compact test projects include [SnapshotComparison.cs](../../tasks/sku-substitution/comparison/SnapshotComparison.cs), which keeps string-array receivers out of spans until both arguments have been evaluated.

The starter suite passed on PostgreSQL. The simulated pack-extension POST passed all 38 control observations with real starter reads and shipping. Qualification found the example on all four entry lookups, the import on ProcessQuery and DomainModelDsl.Source, and the packaged retry method. The five scheduled slots are available for future authoring. No new model sessions ran. Recomputed inputs matched the four prior freezes with their explicit selectors.

## Diagnostic replay of SKU substitution

[Existing repeat 2](../sku-substitution-01/trials.csv) returned a 500 on one of two concurrent requests. We reproduced the 200/500 pair on a clean restore. The server logged PostgreSQL 40001 (serialization failure due to concurrent update) inside EphemeralProcessExecutionException. The endpoint caught PostgresException directly, so it missed this conflict.

In a disposable copy we updated the SDK and project locks, included the test-only array overload and replaced the endpoint's manual retry loop. We appended the following option at preparation time and kept the process and all its decisions unchanged.

```csharp
var resilient = substitution.WithConflictRetries(maxAttempts: 3);
var result = (await resilient.ExecuteAsync(context, id)).RequireResult();
```

The limit includes the initial attempt. A confirmed serialization failure or deadlock can restart the whole transaction. Use repeatable authorization callbacks. All attempts share the original timeout. Cancellation, unknown commit results, ordinary failures, application rejections and post-commit response processing do not trigger a retry. The default command makes one attempt.

| Check | Result |
|---|---|
| Independent substitution schedule, three clean database restores | 38/38 each |
| Previously failing participant test suite on a separate restore | Passed |
| SDK atomic tests including PostgreSQL 17 | 23 passed |
| CLI discovery tests | 45 passed |

Concurrent request timing varies. The SDK test separately forces serialization failures and deadlocks at commit using a deferred trigger and counts attempts with a sequence that survives rollback. It verifies repeated authorization, exhausted retries, a shared deadline, cancellation and a connection fault. The [original trial](../sku-substitution-01/README.md) remains scored as submitted. These replays measure the repaired implementation only.
