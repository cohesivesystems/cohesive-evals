# Compact CLI discovery on SKU substitution

[Evaluation #311](https://github.com/cohesivesystems/cohesive-evals/issues/311) · [Task and replay](../../tasks/sku-substitution/README.md) · [Trials](trials.csv) · [Discovery audit](discovery.csv)

Keep the compact example. It helped authors find the relevant APIs and finish the assignment on a second task. All five compact patches passed all 38 checks and added passing regression tests. Three authors completed before the cap. With existing discovery four patches passed all checks, three added passing tests and none completed before the cap.

| Metric | Existing CLI | Compact example |
|---|---:|---:|
| All application checks passed | 4/5 | 5/5 |
| Added tests passed | 3/5 | 5/5 |
| Both passed and SUBMISSION.md present | 0/5 | 4/5 |
| Completed before cap with all three | 0/5 | 3/5 |
| Median charged tokens | 61,581 | 59,389 |
| Median uncached input | 54,166 | 48,709 |
| Median output | 8,688 | 10,389 |
| Median gross tokens | 1,179,955 | 1,260,112 |
| Median production LOC change | +125 | +132 |
| Median test LOC change | +218 | +212 |
| Median author seconds | 224 | 270 |

Four compact sessions used fewer charged tokens than their paired controls. The median paired saving was 5,001. Total charges fell 6.6% from 309,919 to 289,546. All five compact sessions generated more output and took longer. The earlier reduction in production LOC did not repeat. With seven capped sessions, elapsed time and usage cannot estimate cost to completion.

Across this and the [pack extension comparison](../pack-extension-04/README.md), all ten compact authors opened the example and used less uncached input than their paired controls. Six completed before the cap versus zero with existing discovery. These are small samples from one model on related tasks with different SDK pins and starter fixtures. The single application failure here is too little evidence to estimate a general improvement in correctness.

## Failure review

Existing repeat 1 ran only inherited tests. Existing repeat 2 returned 200 and 500 on concurrent retries where both should succeed. It used a custom endpoint with retries for selected PostgreSQL exceptions. The HTTP result does not establish the underlying exception. Its tests also failed to compile with CS4007. Compact repeat 1 saved passing work and a submission document before the cap. Compact repeat 5 saved passing work without that file.

During development, CS4007 appeared in existing repeat 2 and compact repeats 3, 4 and 5. The compact authors recovered. The [test-only array overload](../../tasks/sku-substitution/comparison/SnapshotComparison.cs) added after the freeze let all four previously uncompilable projects build without changing participant test bodies, including the three historical failures below. On a disposable replay of existing repeat 2, its tests then reached an HTTP 500. This supplemental check leaves the trial scores unchanged. The [compiler regression](../../tasks/sku-substitution/comparison/Program.cs) covers asynchronous calls, equality, order, length and an explicit comparer.

Existing repeat 5 successfully accessed `identity.Grants` immediately after `TryGetIdentityContext`. The nullable scope output from `TryResolveSingleScope` still required a separate guard.

## Discovery and implementation choices

All five compact authors opened `cohesive learn atomic-post` and received the source. In every pair the compact author returned fewer complete lookup pages, used less uncached input around CLI commands and consumed less uncached input overall. The median paired savings in intervals containing CLI activity were 11,136 tokens. Across all sessions, those intervals fell 32% and uncached input fell 11%.

| Total over five sessions | Existing CLI | Compact example |
|---|---:|---:|
| Uncached input | 269,456 | 239,092 |
| After CLI-classified commands | 94,966 | 44,461 |
| After mixed commands including CLI | 72,200 | 68,897 |
| CLI and mixed together | 167,166 | 113,358 |
| After other actions | 75,408 | 83,721 |
| Unassigned | 26,882 | 42,013 |
| CLI shell batches | 229 | 48 |
| CLI batch output bytes | 514,988 | 332,717 |
| Empty / complete lookup pages | 74 / 238 | 22 / 108 |
| Repeated / total signature occurrences | 40 / 835 | 3 / 335 |

All ten patches used `Process.Atomic`, `ProcessQuery.Match` and `PrepareAtomic`. Three existing and five compact authors used `MapAtomicPost`. Compact repeats 1, 3, 4 and 5 saw CS0411 at `Source` and then CS0452 during development. The example includes `using Cohesive.Transitions.Authoring;`, which enables the overload for a domain entity. Repeats 1, 3 and 5 added this import after the error. A useful next change is to surface the required namespace next to that call.

## Earlier failures replayed separately

We preserved the original grades and used disposable copies for diagnosis. No new authors were involved in these replays.

* [Pack extension 04](../pack-extension-04/README.md), existing repeat 5 failed to compile at `identity.Grants` after a successful `TryGetIdentityContext`. The underlying metadata dictionary can return true for an explicit null. [SDK PR #978](https://github.com/cohesivesystems/cohesive/pull/978) checks the value and declares `NotNullWhen(true)` at the identity boundary. With the new packages and refreshed locks, the unchanged application source passed all 38 original checks.
* Compact repeat 2 from that campaign and [guarded repeats 2 and 5](../pack-extension-03/README.md) failed to compile because an array comparison selected a span overload and kept the span alive across an await. In seven comparisons across those three submissions, awaiting the snapshot into a local first cleared CS4007. Two suites passed immediately. Guarded repeat 5 then failed at cleanup because Npgsql received three parameterized DELETE statements in a single prepared command. Running each DELETE separately made that suite pass.

Both new starters demonstrate the [awaited snapshot](../../tasks/sku-substitution/snapshot.cs) in a runnable HTTP test. This is an example for authors. The compiler still rejects spans held across an await. Both fixes are shared, so the new comparison measures the effect of CLI discovery with the fixes in place.

## Design

We ran ten fresh gpt-6.2-sol sessions on the [same fulfillment task](../../tasks/sku-substitution/task.md). The [freeze](freeze.json) records paired randomization with seed 311. Pairs 2, 1 and 4 ran together, then pairs 5 and 3. Each session used an independent workspace and PostgreSQL restore. Both configurations shared the [starter](cohesive-inputs.json), [28 SDK packages](dependency-manifest.json) from e910d9f6, the runnable test fixture, instructions, model, Codex CLI 0.177.3, 45-minute timeout and 60,000 charged-token cap. No prompt mentioned the example. MCP was disabled.

We reused the two CLI directories from [pack extension 04](../pack-extension-04/README.md), with identical hashes across tasks. Only `Cohesive.Sdk.Discovery.dll` differs between arms. The [compact catalog](https://github.com/cohesivesystems/cohesive/pull/972) adds the runnable gate check-in and points to it from four lookup pages. The comparison measures the links and example together.

The [independent checks](../../tasks/sku-substitution/substitution.py) ran against saved submissions even after a budget stop. A control transaction passed the schedule before authoring. Grading uses real participant HTTP responses. A separate clean restore runs each test suite. We count a test patch and a successful test execution separately from passing inherited tests alone. Document presence checks the file, not its content. LOC is net nonblank line change including comments. All sessions enter the medians.

Charged tokens are uncached input plus output. Gross usage also includes cached input. A final usage update can cross the cap. Discovery intervals associate completed actions with the next usage update, including mixed activity. They also contain context. Exact per-tool costs cannot be recovered from them. CLI bytes include combined commands, while lookup counts include only complete JSON pages.
