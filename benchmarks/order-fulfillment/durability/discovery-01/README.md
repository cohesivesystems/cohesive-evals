# Why the Cohesive submission added an operation store

[Investigation #185](https://github.com/cohesivesystems/cohesive-evals/issues/185) follows the [100k matched turn](../matched-01/cohesive). The author **used native durable execution**. It added a second layer for the public request identity, the 1,000-operation limit, HTTP receipts, dispatch tracking and polling. The durable service starts with an application-generated GUID. The SDK therefore handles retries of the same internal operation, while the application owns retries of the customer's request ID.

## What the original submission did

The [starting queue](../../conditions/cohesive/src/Fulfillment.Application/OperationQueue.cs) already generated GUIDs, maintained separate request and operation maps, serialized admission, rejected new identities at capacity and kept completed outcomes. The [submitted patch](../matched-01/cohesive/submission.patch) largely preserved those responsibilities.

| Responsibility | Matched submission | Existing native path |
|---|---|---|
| Public identity and receipt | OperationStore compares serialized request IDs and payloads, then generates a GUID. | AcceptedProcessIntent.FromRequestId derives stable native identities from the opaque request key. AcceptedApi maps the receipt. |
| Capacity and replay | A semaphore protects lookup, count and insert. | The explicit worker catalog accepts maximumRetainedInstances. The authority enforces the limit per scope and resolves replay and conflict before charging a slot. |
| Dispatch and results | OperationQueue scans pending rows. DurableFulfillment calls StartAsync and ReadProcessResultAsync. The worker copies the terminal result into PostgreSQL. | MapServiceAcceptedProcess binds HTTP to the native dispatcher and retained-value repository. |
| Crash instrumentation | Two admission hooks bracket a SQL commit. The result hook runs inside another SQL transaction. | The guided pilot uses a separate test host intercepting scheduler RPCs at the corresponding boundaries. |

See the [guided API declaration and catalog](../pilot/cohesive/baseline.patch), [route binding](../pilot/cohesive/overlay/src/Fulfillment.Application/AcceptedFulfillment.cs) and [scheduler hooks](../pilot/cohesive/overlay/tests/Fulfillment.TestHost/SchedulerHooks.cs). The guided implementation [passed the same recovery and capacity requirements](../pilot/cohesive/evidence) on the same SDK revision. Its existence establishes feasibility, not that the two designs require equal effort or that the guided test host was available to the author.

## A gap in the convenience API

The matched submission selected AddCohesiveDurableTaskServices. Its [worker registration](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/adapters/Cohesive.Adapters.DurableTask/DurableTaskServiceProcessProvider.cs#L141-L155) calls [Complete](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/adapters/Cohesive.Adapters.DurableTask/DurableTaskServiceProcessProvider.cs#L80-L86), which builds the worker catalog from plans alone. The [catalog constructor](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/adapters/Cohesive.Adapters.DurableTask/DurableTaskSequentialProcessPlanCatalog.cs#L43-L78) defaults to an unlimited policy. The [admission code](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/adapters/Cohesive.Adapters.DurableTask/DurableTaskProcessStartAdmission.cs#L178-L205) consults that policy. Mapping AtCapacity(503) alone cannot enforce a quota.

The pinned convenience registration exposes no argument to pass the required limit. The guided pilot constructs the catalog explicitly with a limit of 1,000. This explains a real obstacle to removing the application admission layer on the chosen path. It does **not** require a separate result table. The matched author already fetched native terminal values successfully. A local copy gives its existing GET endpoint and the requested before-result-commit hook a straightforward implementation.

## Evidence and limits

The [packet](../matched-01/cohesive/dispatch.json) explicitly allowed PostgreSQL admission and result storage and required a native workflow. It did not require native ownership of the public lifecycle. It named commit hooks but gave no example of observing a scheduler commit. Persisting the existing queue was a valid response to that task. Treating the application store as a correctness error would change the evaluation after the run.

The original image lacked rg, unzip and python3. The author attempted each and subsequently built .NET inspection tools. Before the first application edit, recorded command output included the catalog's maximumRetainedInstances parameter and the service start and result APIs. It contained no occurrences of AcceptedApi, MapServiceAcceptedProcess or FromRequestId. The last usage report before the first edit showed 61,596 charged tokens. That includes reading the application and other work. It cannot be attributed entirely to SDK discovery.

The NuGet packages contain READMEs. The ASP.NET guide describes the HTTP pair and the Durable Task guide describes native registration. The catalog parameter appears in XML documentation. The [full walkthrough](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/docs/design/accepted-process-api.md) linked from the README was outside the disconnected workspace. A symbol in command output establishes availability only. Neither that evidence nor a single replay establishes the author's motivation.

## Guide exposure trial

I repeated the Cohesive turn with only the 24 bundled Cohesive package READMEs extracted verbatim into `docs/`. The new [dispatch](run/dispatch.json) matches the original packet, 85 existing file digests, empty database digest, model, controller, time limit and token policy. There were no new instructions about architecture, and the earlier solution was withheld. This is an independent development turn, outside the matched comparison.

The [exposure summary](exposure.json) records one-based command ordinals. The cutoff is the first command editing application source, identified by reviewing the tool actions. Temporary inspection programs and generated build outputs are outside that definition. For each listed symbol, the summary records case-sensitive substring matches in completed command outputs before that cutoff. It does not count private reasoning, command arguments, or source written after the cutoff. The shared archive keeps the tool outcomes and usage events but omits the raw output. The usage figures are independently replayable. The symbol matches are a derived observation from the local logs.

| Observation before the first application edit | Original | Guides extracted |
|---|---:|---:|
| First application edit, command number | 20 | 19 |
| Last recorded token charge | 61,596 | 49,294 |
| Output included MapServiceAcceptedProcess | No | Yes |
| Output included FromRequestId | No | Yes |
| Output included maximumRetainedInstances | Yes | Yes |

In command 8 of the new turn the author opened the ASP.NET package guide at its accepted-process section. None of the 24 READMEs contains the catalog argument name. Both sessions found that name through tooling, so a missing symbol alone cannot account for the application-level quota.

## What changed in the replay

The original passed 11/11 independent cases. The replay [passed 10/11](run/grade.json). The first overflow request returned HTTP 500 instead of 503. At 1,000 identities the submission calls `ProcessStartResult.Conflict(ProcessStartDisposition.QuotaExceeded)`. The [pinned factory](https://github.com/cohesivesystems/cohesive/blob/3fa9fad4a1f0728053158e8420230c8defdce9b2/src/Cohesive/Execution/ProcessStartContracts.cs#L355-L368) throws for that argument before the HTTP capacity mapping can run. The evaluator stopped that case before checking replay and conflict at capacity or restarting the full store.

Separately, the [submitted test project](run/tests.json) failed offline restore with NU1101, so its assertions never ran. The [session](run/session.json) stopped at 100,898 charged tokens on the first report over 100,000. Both turns ended without submission notes. The archive preserves the unmodified submission.

The [guide trial patch](run/submission.patch) used AcceptedApi, MapServiceAcceptedProcess and FromRequestId. It also selected an explicit worker catalog, so the convenience method's limitation no longer constrained this author. It left that catalog unlimited. FulfillmentAdmissions counts identities in PostgreSQL and implements IProcessExecutionValueRepository. FulfillmentDispatch admits work to the scheduler, reads the native terminal value and copies it to that table. The application still brackets admission and result commits with the evaluator hooks.

This weakens two single-cause explanations. Making the HTTP API visible did not remove the application store, and switching to the lower-level catalog did not prompt the author to configure its limit. The existing application boundary, the task's explicit permission and the ease of instrumenting local SQL commits are plausible contributors. Neither trial isolates which of these mattered most.

## What to change

1. [Cohesive issue #664](https://github.com/cohesivesystems/cohesive/issues/664) tracks exposing the retention policy on the service registration path. Put the limit, conflict and capacity mappings, direct start dispatcher and retained-value repository in one shipped example. Document which component owns the identity and why an HTTP error mapping alone cannot enforce the policy.
2. Make the offline guides equally accessible across conditions. A documentation intervention should be reported separately from the SDK or framework condition.
3. If the benchmark is intended to test native lifecycle ownership, state that objective explicitly in a separately versioned task. For a neutral recovery comparison, keep both architectures eligible. Provide an equivalent test-host observation boundary for scheduler-owned commits so a native implementation can be evaluated without writing a second database transaction. Test that change independently from guide exposure.

## Reproduction

Use the [matched setup](../matched-01) and the same exec server. From the driver directory, the first invocation below consumes a new model turn. The second grades that local turn. The archive audit requires no model call.

```sh
out=/tmp/new-guide-trial
python3.13 matched_durability.py cohesive "$binary" "$out" --package-guides
python3.13 matched_durability.py cohesive "$binary" "$out" --package-guides --grade-to "$out/evidence"
python3.13 -m unittest test_matched_durability
```

The [bounded registration follow-up](../retention-01) repeats this guide trial with the updated adapter and checks the same release against the guided test host.
