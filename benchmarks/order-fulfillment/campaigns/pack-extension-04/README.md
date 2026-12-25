# Compact Process.Atomic discovery for pack extension

[Evaluation #306](https://github.com/cohesivesystems/cohesive-evals/issues/306) · [SDK PR #972](https://github.com/cohesivesystems/cohesive/pull/972) · [Trials](trials.csv) · [Discovery audit](discovery.csv) · [Replay](../../tasks/pack-extension/README.md)

Keep the runnable example in CLI discovery. All five compact authors found it without prompting and passed all 38 independent checks. Three finished the assignment within budget. The existing CLI produced three application passes and no completed sessions. This is evidence from one task, one model and five pairs. Repeat on another task before generalizing.

| Outcome | Existing CLI | Compact example |
|---|---:|---:|
| Application passes | 3/5 | 5/5 |
| Added tests that passed | 3/5 | 4/5 |
| Both pass and SUBMISSION.md present | 0/5 | 4/5 |
| Completed before cap with all three | 0/5 | 3/5 |
| Median charged tokens | 61,298 | 55,197 |
| Median uncached input | 54,861 | 45,527 |
| Median output | 7,321 | 10,594 |
| Median gross tokens | 1,126,844 | 1,181,626 |
| Median production LOC change | +144 | +121 |
| Median test LOC change | +177 | +201 |
| Median author seconds | 210 | 270 |

Four pairs used fewer charged tokens with the example. Median paired savings were 5,811 tokens. Total charges fell from 306,194 to 280,378. All five compact authors wrote fewer production lines, wrote more test lines, generated more output tokens and took longer. The cap ended all five existing sessions and two compact sessions, so these figures cannot estimate time or cost to completion.

Compact repeat 4 had a submission document and passing application and test checks when interrupted. We count document presence only. Compact repeat 2 passed application checks but its tests failed to compile. Two `SequenceEqual(await BusinessViews(...))` calls held a span across an await (CS4007), also seen in the [prior campaign](../pack-extension-03/README.md). Await the snapshot into a local before comparison.

## Discovery

All five compact sessions ran `cohesive learn atomic-post` and got the example source once. Each used fewer CLI command batches, returned fewer complete lookup pages and consumed less uncached input around CLI activity than its paired control. Median paired savings in those intervals were 18,395 tokens. Some of that headroom went to other work.

| Total across five sessions | Existing | Compact |
|---|---:|---:|
| Uncached input | 271,729 | 226,853 |
| After CLI-classified actions | 93,174 | 35,126 |
| After mixed actions including CLI | 102,532 | 77,326 |
| After other actions | 48,808 | 77,554 |
| Unassigned | 27,215 | 36,847 |
| Shell batches including CLI | 136 | 44 |
| Output bytes from those batches | 618,725 | 316,318 |
| Empty / complete lookup pages | 80 / 285 | 25 / 134 |
| Repeated / total signature occurrences | 45 / 1,052 | 1 / 449 |

CLI and mixed intervals together fell 43% from 195,706 to 112,452 uncached tokens. Total uncached input fell 17%. Signature counts include related results and identify repeats by package, namespace and signature within a session.

## What the authors built

All ten patches used `Process.Atomic` and `ProcessQuery.Match`. The difference appeared in host composition. Use of `PrepareAtomic` went from 3/5 to 5/5 and use of `MapAtomicPost` went from 2/5 to 4/5. These are source observations, including unfinished patches.

The example sets a 4 KiB byte limit for its small ticket projection. All ten authors instead used `int.MaxValue` or `long.MaxValue` for the reservation match. The starter also uses a very large byte limit for order details. A useful follow-up would be to demonstrate a projection-specific byte budget in the starter and explain how to choose one. The row cardinality bound still applies.

Existing repeat 3 returned 200 and 500 for two simultaneous retries where both should succeed. Its endpoint used a single service execution and threw on non-success after checking for forbidden access. The HTTP observation alone cannot identify the underlying exception. Existing repeat 5 failed to build with CS8602 at `identity.Grants`. [TryGetIdentityContext](https://github.com/cohesivesystems/cohesive/blob/bb813398352c8accb5ba4c4c2049e8a30f04706b/src/Cohesive.Identity/OperationContextIdentityExtensions.cs#L72) exposes a nullable output even on success. Verify the success contract before adding a nullability annotation.

## How we ran it

Five randomized pairs of fresh gpt-6.2-sol sessions used the same [pack extension task](../../tasks/pack-extension/task.md), [starter](cohesive-inputs.json), PostgreSQL snapshot and [28 SDK packages](dependency-manifest.json) from bb813398. Each pair ran concurrently with separate workspaces and databases. The first batch contained pairs 3, 1 and 5. The second contained 2 and 4. The [freeze](freeze.json) records seed 306, the launch order and hashes. Pairing controls for launch conditions. Each author generated its own solution.

We verified that only `Cohesive.Sdk.Discovery.dll` differed between the two CLI directories. The compact version from [eaecb3cc](https://github.com/cohesivesystems/cohesive/commit/eaecb3cc) adds a runnable gate check-in and points to it from the first lookup page for `Process.Atomic`, `ProcessQuery`, `PrepareAtomic` and `MapAtomicPost`. The task packet gave no hint about the example. This measures the example and its discovery links together. MCP was disabled.

The controller allowed 45 minutes and 60,000 charged tokens per session. Charged tokens count uncached input plus output. Gross usage includes cached input. The final usage update can cross the cap. Medians include capped sessions. LOC measures the net change in nonblank lines including comments. We graded saved patches independently of author completion, separating the 38 application observations from execution of the participant test suite. Passing inherited tests alone earns no added-test credit.

The [audit](../../tasks/pack-extension/discovery_cost.py) groups actions by the next usage update. Mixed intervals include other actions alongside CLI activity. These counts include context and cannot isolate the exact token cost of a tool. Output bytes include whole shell batches. Lookup counts cover complete JSON responses only. The example marker detects returned source, which cannot establish how much the model used.
