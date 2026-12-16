# Pack extension with the improved Cohesive starter

[Evaluation #317](https://github.com/cohesivesystems/cohesive-evals/issues/317) · [Five current trials](trials.csv) · [Original 20 trials](../pack-extension-01/trials.csv) · [Discovery audit](discovery.csv) · [Starter reads and code comparison](starter-audit.md)

Cohesive passed all 38 application checks and its added tests in every trial. Four sessions finished within the budget. That matches native Alchemy on all three counts. Median charged usage was 5% lower than native Alchemy, 1.93 times conventional C# and 2.55 times raw SQL Alchemy. The difference from native Alchemy is small compared with the range of current Cohesive attempts (42,969–61,854). These data support a similar performance range on this task.

| Stack | Application | Added tests | Finished | Charged | Gross | Seconds | Δ production LOC | Δ test LOC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Raw SQL Alchemy | 5/5 | 5/5 | 5/5 | 21,347 | 205,496 | 126 | +73 | +201 |
| Conventional C# | 5/5 | 5/5 | 5/5 | 28,263 | 311,841 | 166 | +79 | +232 |
| **Current Cohesive** | **5/5** | **5/5** | **4/5** | **54,530** | **876,336** | **258** | **+125** | **+180** |
| Native Alchemy | 5/5 | 5/5 | 4/5 | 57,404 | 1,003,531 | 273 | +108 | +195 |
| Original Cohesive | 2/5 | 1/5 | 0/5 | 60,764 | 984,526 | 179 | +141 | 0 |

Only the current Cohesive row used fresh sessions. We checked the [original plan](../../tasks/pack-extension/freeze.json) and reproduced all 20 historical rows from saved evidence. Both runs used gpt-6.2-sol, Codex CLI 0.177.3, the same [task](../../tasks/pack-extension/task.md), architecture-specific constraints, grader, 45 minutes and 60,000 charged tokens. The original panel ran five blocks of four stacks. The new run launched five isolated Cohesive sessions together. Timing and model variability limit historical comparisons. Starter size and architectural requirements differ. In particular, native Alchemy also coordinates aggregate events with warehouse state.

Costs, elapsed author time and changes in nonblank lines including comments are medians over all five sessions. Charged tokens count uncached input plus output. Gross includes cached input. A final usage update can exceed the limit. Finished requires controller completion, all application checks, passing added tests and a submission document. Current repeat 2 had all artifacts and passed both grades at cutoff. Its controller stopped at 61,854 tokens. Every original Cohesive session hit the cap, which limits comparisons of cost and time to completion.

## Remaining gap

Median Cohesive production changes fell by 16 lines from the original panel, but still exceeded native Alchemy by 17 lines. The larger token gap is in input. Current Cohesive used a median 43,820 uncached input tokens and 10,385 output tokens, versus 20,798 and 7,465 for conventional C#, and 16,271 and 5,443 for raw SQL Alchemy. The component medians need not sum to the median total. A useful next experiment is to reduce the amount of host and query code authors have to inspect, holding SDK and CLI fixed.

## Discovery and implementation

All five authors opened `cohesive learn atomic-post` and used `ProcessQuery.Match`, `PrepareAtomic` and `WithConflictRetries`. The first tool output naming the retry option in each trace was the PrepareAtomic summary. Attempt limits ranged from 5 to 12. Three authors used `MapAtomicPost` and two wrote endpoint handlers. Every match used `long.MaxValue` as the byte limit. Cardinality was bounded, but the example's small byte budget did not carry over. These checks do not measure memory consumption with large records.

| Total in five Cohesive sessions | Original | Current |
|---|---:|---:|
| Uncached input | 279,814 | 218,299 |
| Uncached input after CLI-classified actions | 84,261 | 31,832 |
| Uncached input after mixed actions including CLI | 126,686 | 97,223 |
| Combined CLI and mixed | 210,947 | 129,055 |
| CLI shell batches | 137 | 35 |
| Output bytes from those batches | 648,782 | 307,701 |
| Empty / complete lookup pages | 78 / 277 | 20 / 108 |
| Repeated / total signature occurrences | 68 / 1,053 | 2 / 328 |

The [discovery audit](discovery.csv) uses [the same classifier](../../tasks/pack-extension/discovery_cost.py) on the original `pack-297` and new `atomic-current` traces. It associates instructions and tool returns with the next usage update. Mixed intervals include other activity and context, so the 39% decrease in combined CLI and mixed input is approximate attribution. Uncached input overall fell 22%. Only complete JSON lookup pages contribute to page and signature counts. The SDK, catalog and test fixture changed together. The earlier [matched comparison](../pack-extension-04/README.md) isolates the CLI change on a fixed SDK.

## Starter qualification

[Evaluation #314](https://github.com/cohesivesystems/cohesive-evals/issues/314) · [Replay instructions](../../tasks/pack-extension/README.md) · [Freeze](freeze.json) · [Package hashes](dependency-manifest.json) · [Starter hashes](cohesive-inputs.json)

The default pack panel uses the 28 application packages at [a8bfd322](https://github.com/cohesivesystems/cohesive/pull/984) and the Release CLI at [e55ce398](https://github.com/cohesivesystems/cohesive/pull/972). These are separate development builds. The CLI now identifies the import for `q.Source(domainEntity)` in lookup and beside the call in `cohesive learn atomic-post`. New compact test projects include [SnapshotComparison.cs](../../tasks/sku-substitution/comparison/SnapshotComparison.cs), which keeps string-array receivers out of spans until both arguments have been evaluated.

The starter suite passed on PostgreSQL. The simulated pack-extension POST passed all 38 control observations with real starter reads and shipping. Qualification found the example on all four entry lookups, the import on ProcessQuery and DomainModelDsl.Source, and the packaged retry method. Recomputed inputs matched the four prior freezes with their explicit selectors.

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
