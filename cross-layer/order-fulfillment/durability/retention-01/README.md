# Bounded service registration in native fulfillment

[Evaluation #187](https://github.com/cohesivesystems/cohesive-evals/issues/187) follows [the guide trial](../discovery-01) and [SDK issue #664](https://github.com/cohesivesystems/cohesive/issues/664). The [adapter prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-54b97c78) from [SDK PR #666](https://github.com/cohesivesystems/cohesive/pull/666) adds a positive per-process, per-authority retention limit to the service registration path. The existing overload stays unlimited. The shipped README shows bounded registration, HTTP admission, direct polling and error mapping together.

## Comparison

The updated SDK supports native ownership in the guided implementation. The independent author still chose a PostgreSQL admission and result table. Both passed all independent cases.

| Cohesive implementation | Independent cases | Submitted tests | Charged tokens | Public admission and results |
|---|---:|---|---:|---|
| [Original](../matched-01/cohesive) | 11/11 | Passed | 100,686 | Application |
| [Guides exposed](../discovery-01/run) | 10/11 | Offline restore failed | 100,898 | Application |
| [Updated adapter and guide](run) | [11/11](run/grade.json) | [Passed](run/tests.json) | 100,106 | Application |
| [Updated guided implementation](guided) | 11/11 | Maintainer checks only | Unmetered | Scheduler |

All three author turns reached the token cutoff. The [new turn](run/session.json) ran for 640.7 seconds and left tests and submission notes. No repairs were made after cutoff. The submitted suite ran in its default mode. The independent verifier exercised capacity separately. The earlier guide trial returned 500 on overflow. The new SQL implementation handles overflow directly, so the improved grade does not test the SDK quota option. The guided run exercises that option.

## What changed in the benchmark

One fresh Cohesive turn used the [guide trial's packet](../discovery-01/run/dispatch.json), model, controller, empty database, 45-minute deadline and 100,000 uncached input plus output token limit. The controller interrupts at the first report reaching the limit. Both turns saw the 24 offline package guides. Only the Durable Task package, its extracted guide, the project reference and lock changed. The [source delta](source.json) lists the three changed inputs before guide extraction. The original author task still permits application storage and requires the author to implement crash hooks. The participant had no access to the guided code or grading results.

The [four other arms](../matched-01) are the original runs. Conventional .NET, Temporal, Effect and Alchemy each passed 11/11 and their own suites. Each kept application-owned identity and result storage. These observations are development evidence. A single fresh turn cannot separate sampling variation from the joint change in SDK and documentation.

## What the author chose

The [submission](run/submission.patch) registers the high-level service provider with its unlimited default. It declares AcceptedApi, calls StartAsync and reads the authorized terminal result via ReadProcessResultAsync. It generates a GUID in PostgreSQL and derives the scheduler identity from that stored ID. FulfillmentAdmissions serializes the public request-key lookup, conflict and 1,000-row capacity check. A hosted reconciler starts pending operations and copies terminal values back into the same table.

The author's SUBMISSION.md identifies a concrete benefit. HTTP admission and result reads can return without a scheduler call on the request thread. That choice adds a dispatch acknowledgement to reconcile and a second result commit. The hooks observe SQL commits, while the guided test host observes native scheduler commits. These are different persistence boundaries with the same external recovery requirements. No scheduler outage or HTTP latency comparison was performed.

The third completed command output included the shipped example with `maximumRetainedInstances: 1000`, FromRequestId and MapServiceAcceptedProcess. This observation comes from the local tool output. The public trace preserves metering and command outcomes only. Exposure establishes that the option was available early. It cannot establish the author's motivation. A useful next test would provide evaluator-owned observation of scheduler commits to the author while preserving the same behavioral requirements.

## Guided integration

The [guided patch](guided.patch) replaces the pilot's explicit catalog, worker, start dispatcher and result repository wiring with service registration and provider binding. It adds six lines and removes 29 across the three application files. The fulfillment process, transition receipts and [test host](../pilot/cohesive/overlay/tests/Fulfillment.TestHost) are unchanged. The production application uses the scheduler for identity, quota and results.

```csharp
builder.Services.AddCohesiveDurableTaskServices(
    client => client.UseDurableTaskScheduler(scheduler),
    worker => worker.UseDurableTaskScheduler(scheduler),
    maximumRetainedInstances: 1000);
```

All [ten recovery scenarios](guided) passed on a locked build. Each used a fresh scheduler and PostgreSQL instance. The test host intercepted scheduler commits and business transitions. The [ordinary application](guided/capacity.json) admitted 1,000 identities, returned an empty 503 on overflow, replayed an existing receipt and rejected changed input with 409 before and after restart. Only the worker and HTTP host were stopped. Databases and scheduler stayed available. This check establishes feasibility and has no authoring budget.

## Reproduction

The [manifest](dependency-manifest.json) pins one evaluation package. To rebuild from SDK commit `54b97c781baf5f72c3e47bebd2070127b53f0b8a`, set `trial` to the absolute path of this directory. Use the original [evaluation packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-3fa9fad4) in your NuGet cache. [pinned.targets](pinned.targets) substitutes those package dependencies for SDK project references. For an exact replay use the archived package bytes.

```sh
dotnet pack src/adapters/Cohesive.Adapters.DurableTask -c Release -o /tmp/adapter-feed \
  -p:Version=0.1.0-eval.54b97c78 -p:DirectoryBuildTargetsPath="$trial/pinned.targets"
```

Use the [matched prerequisites](../matched-01) and Linux exec server. From the driver directory the first invocation consumes a fresh model turn. The second grades the frozen submission. The unit tests audit the archive offline.

```sh
out=/tmp/new-retention-trial
python3.13 matched_durability.py cohesive "$binary" "$out" --package-guides --service-retention
python3.13 matched_durability.py cohesive "$binary" "$out" --package-guides --service-retention --grade-to "$out/evidence"
python3.13 -m unittest test_matched_durability
```

For the guided check, materialize the [pilot](../pilot#reproduce) through step 2. Apply [adapter.patch](adapter.patch) and [guided.patch](guided.patch) at the materialized root. Replace the old Durable Task adapter in packages with the archived one. Follow pilot steps 3 and 4 and the capacity portion of step 5. Compare the input hashes with [the recorded build](guided/build-manifest.json).

The [evaluator-owned observer trial](../observer-01) follows up with a fresh author, an optional startup callback and a hidden test host.
