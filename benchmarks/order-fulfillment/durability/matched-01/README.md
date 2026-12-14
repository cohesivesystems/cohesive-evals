# Native fulfillment with matched authoring budgets

[Issue #183](https://github.com/cohesivesystems/cohesive-evals/issues/183) follows the [first native comparison](../typescript/native). This development rehearsal gives each of five independent GPT-6.2-sol sessions 45 minutes or 100,000 uncached input plus output tokens. The controller interrupts on the first usage update at or above the limit. All five start from application source without a prior participant solution, access only their own disconnected workspace and services, and receive no evaluator feedback. Sessions overlap in two batches. Elapsed time includes tool calls. One session per arm provides no reliable productivity ranking.

## Results

All five frozen submissions passed the ten recovery cases and the separate 1,000-identity capacity check. All five submitted test suites passed. No maintainer changes were applied to the candidates. Two author turns were interrupted, so passing software and a completed turn are distinct outcomes.

| Submission | Independent cases | Submitted tests | Charged tokens | Stop | Seconds | Source +/− |
|---|---:|---|---:|---|---:|---:|
| [Conventional .NET](conventional) | 11/11 | Passed | 90,443 | Completed | 412.1 | 414/113 |
| [Cohesive](cohesive) | 11/11 | Passed | 100,686 | Budget | 419.8 | 378/102 |
| [Temporal](conventional-typescript) | 11/11 | 13/13 | 59,231 | Completed | 411.2 | 376/107 |
| [Effect](effect) | 11/11 | 14/14 | 100,078 | Budget | 403.9 | 341/91 |
| [Alchemy](alchemy) | 11/11 | 16/16 | 76,801 | Completed | 395.6 | 366/105 |

Cohesive crossed the limit by 686 tokens and omitted submission notes. Effect crossed by 78 tokens after writing tests and notes. The TypeScript counts include inherited tests with zero skips. Each .NET suite is an executable with a successful exit code. Source additions and deletions come from `git apply --numstat` under `src/`, including instrumentation and migrations. They measure edit volume only.

The closest within-language comparison is between the two .NET submissions. Cohesive retained the process structure but the author still built a separate admission and result layer. In this pair, the native binding saved little source churn overall and the Cohesive turn consumed more charged tokens. A repeat with explicit guidance on using the native retention authority could test whether API discovery influenced the design.

## What is matched

The [driver](../../full-stack/driver/matched_durability.py) generates packets with the same durable fulfillment requirements and crash boundaries. Engine and launch instructions differ. Each dispatch records the exact packet and starting file digests. The TypeScript overlays retain their pinned npm packages. Conventional .NET uses the Durable Task 1.25.0 dependencies from the reference. Cohesive uses only the project file and lock changes from the prior pilot, with published SDK 3fa9fad4. Both .NET inputs passed a locked offline build before dispatch. Neither received the reference implementation.

The starting applications have different setup contracts. The TypeScript hosts inherit a database with a held legacy order and run their migration twice. The .NET hosts start from an empty PostgreSQL database and initialize through their existing seed command. Both receive the same independent test orders and inventory. The .NET order endpoints omit the TypeScript quantity-limit field. The physical observer uses each fixture's original table mapping.

All five use the [same recovery verifier](../typescript/recovery.py) with separate databases and schedulers per independent case. An acknowledged result must be recovered at the original URL within 120 seconds without another POST. The verifier checks committed business state, follow-up work, retained outcomes, duplicate and conflict handling, and persistent capacity. Before grading new submissions the existing conventional .NET pilot passed the shared control, post-submission crash and capacity cases with the scheduler configuration key adapted. Submitted tests are separate from these checks. A passing independent case does not establish exact hook placement or the absence of transient effects between observations.

## Reproduce

Use the pinned Docker SDK and PostgreSQL images from the driver, the [local Temporal image](../typescript/native), and the pinned [Durable Task emulator](../dependency-manifest.json). The .NET offline feed is populated from the local NuGet package cache using the trusted application locks. Supply the [Linux exec server](../../campaigns/multi-model-preview-01/gpt-typescript-01) as `binary`. From the repository root, the following example uses a new output directory. Only the first driver invocation consumes a model turn.

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
arm=cohesive
out=/tmp/new-matched-$arm
python3.13 matched_durability.py "$arm" "$binary" "$out"
python3.13 matched_durability.py "$arm" "$binary" "$out" --grade-to "$out/evidence"
```

Other arm values are `conventional`, `conventional-typescript`, `effect` and `alchemy`. Only conventional-typescript requires adding `--temporal-image "$image"` to both commands. To audit committed patches, input files, database digests and metering without a new model call, run `python3.13 -m unittest test_matched_durability` in that driver directory.

## Design observations

The five authors all put a public identity and result store in PostgreSQL and used the prescribed engine for durable execution. The original TypeScript conditions share a fulfillment module. Both Cluster solutions depend on the same underlying engine. Neither the stack names nor the patch sizes isolate the effect of a particular library.

* [Conventional .NET](conventional/submission.patch) registers a Durable Task orchestrator and six activities including result publication. A hosted dispatcher bridges admission and scheduling.
* [Cohesive](cohesive/submission.patch) binds the existing process to the native durable provider and uses the start and process result APIs. The author also built an admission and result store plus a reconciliation worker. The process revision changed from 7 to 8 and the explicit two-second inventory read timeout was removed. This differs from the [guided implementation](../pilot), which uses the native authority for the retention limit and preserves the process.
* [Temporal](conventional-typescript/submission.patch) separates eligibility, stock, order, reservation, refund and publication into activities. As in conventional .NET, the result transaction occurs inside the last activity. The before-result-commit marker therefore tests interruption of publication before the engine has closed the workflow. It cannot demonstrate a crash in a post-closure publication window.
* [Effect](effect/submission.patch) uses SingleRunner and ClusterWorkflowEngine with SQL persistence and idempotency receipts for each business mutation.
* [Alchemy](alchemy/submission.patch) wraps ClusterWorkflowEngine with the Domain sagaEngine adapter. Cluster owns the workflow history and the application publishes a completed exit to the retained result row.

The [earlier shared-store diagnostic](../typescript/successive) applies to the original 60k submissions only. It is independent of the fresh measurements here.

## Cohesive follow-up

The [guide exposure trial](../discovery-01) kept the original Cohesive packet and seed while making the bundled package guides visible. It distinguishes discovery of the HTTP route helpers from ownership of the persistent identity limit and terminal results.
